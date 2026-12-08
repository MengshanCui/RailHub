from fastapi import APIRouter, WebSocket, status, WebSocketDisconnect, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from uuid import uuid4
import time  # 需要添加time模块用于时间戳
import asyncio
from datetime import datetime
from typing import Annotated, Optional
from pydantic import BaseModel, Field
from app.core.connection import pool


import os
import json
import uuid
import time
import logging
import asyncio
import sqlite3
from pydantic import BaseModel
from typing import Optional
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_chroma import Chroma
from langchain.chains import create_retrieval_chain
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda
from langchain.schema import AIMessage, HumanMessage
from app.utils.mainReranker import format_docs

from transformers import AutoTokenizer, AutoModelForCausalLM, TextIteratorStreamer
import torch
from fastapi import Depends, Request, Security
import logging
from threading import Thread, Event
from app.modules.route.chatRouter import ChatRequest, SimpleSQLiteChatHistory, format_response  # 导入 chatRouter 的 ChatRequest 和 SimpleSQLiteChatHistory

logger = logging.getLogger("chatRouter")


router = APIRouter(prefix="/railsRutgers")  # 统一前缀


# === 基础配置 ===
CHROMADB_DIRECTORY = "../paperChroma_db"
CHROMADB_COLLECTION_NAME = "railPaper"
PROMPT_TEMPLATE_TXT = os.environ.get("RAIL_PAPER_PROMPT_PATH", "../../prompt_template.txt")

model = ChatOpenAI(
    base_url="https://api.mistral.ai/v1",
    api_key=os.environ["MISTRAL_API_KEY"],
    model="open-mistral-7b",
)

embeddings = OpenAIEmbeddings(
    base_url="https://api.mistral.ai/v1",
    api_key=os.environ["MISTRAL_API_KEY"],
    model="mistral-embed",
    check_embedding_ctx_length=False,
)

vectorstore = Chroma(
    persist_directory=CHROMADB_DIRECTORY,
    collection_name=CHROMADB_COLLECTION_NAME,
    embedding_function=embeddings,
)
retriever = vectorstore.as_retriever(search_type="mmr", search_kwargs={"k": 5})

with open(PROMPT_TEMPLATE_TXT, "r", encoding="utf-8") as f:
    prompt_text = f.read().replace("{question}", "{input}")
prompt_template = ChatPromptTemplate.from_template(prompt_text)

wrapped_retriever = RunnableLambda(lambda x: retriever.invoke(x["input"]))
combine_chain = RunnableLambda(lambda x: {
    "context": format_docs(x["context"], x["input"]),
    "input": x["input"]
}) | prompt_template | model

chain = create_retrieval_chain(retriever=wrapped_retriever, combine_docs_chain=combine_chain)


@router.post("/railChat")
async def railChat(req: ChatRequest):
    try:
        session_id = req.session_id
        user_input = req.prompt.strip()

        memory = SimpleSQLiteChatHistory(session_id=f"{session_id}")
        memory.add_user_message(user_input)
        history = memory.messages[-6:]

        memory_text = "\n".join([f"{m.type}: {m.content}" for m in history])
        result = chain.invoke({"input": memory_text})
        # logger.info(f"Chain result: {result}")
        reply = result.get("answer")

        if hasattr(reply, "content"):
            output = reply.content
        else:
            output = str(reply)

        memory.add_ai_message(output)
        formatted = format_response(output)

        async def stream():
            chunk_id = f"chatcmpl-{uuid.uuid4().hex}"
            sent_chunks = set()  # 用于跟踪已发送的块，避免重复

            for line in formatted.split("\n"):
                if line.strip() and line not in sent_chunks:  # 避免发送空行或重复行
                    sent_chunks.add(line)
                    chunk = {
                        "id": chunk_id,
                        "object": "chat.completion.chunk",
                        "created": int(time.time()),
                        "choices": [{
                            "index": 0,
                            "delta": {"content": line + "\n"},
                            "finish_reason": None
                        }]
                    }
                    # logger.info(f"Streaming chunk: {chunk}")
                    yield f"{json.dumps(chunk)}\n"
                    await asyncio.sleep(0.1)  # 模拟流式传输的延迟

            # 发送结束标志
            yield json.dumps({
                "id": chunk_id,
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "choices": [{
                    "index": 0,
                    "delta": {},
                    "finish_reason": "stop"
                }]
            }) + "\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

        # return JSONResponse(content={"message": formatted})

    except Exception as e:
        logger.error(f"处理失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))

