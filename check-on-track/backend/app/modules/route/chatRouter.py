from fastapi import APIRouter, WebSocket, status, WebSocketDisconnect, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from uuid import uuid4
import time  # 需要添加time模块用于时间戳
import asyncio
from datetime import datetime
from typing import Annotated, Optional, Any, Dict, List
from pydantic import BaseModel, Field
from app.core.connection import pool
from huggingface_hub import snapshot_download
from langchain_huggingface import HuggingFacePipeline, HuggingFaceEmbeddings  # Updated imports

from transformers import AutoTokenizer, AutoModelForCausalLM, pipeline, BitsAndBytesConfig
from langchain.globals import set_debug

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


logger = logging.getLogger("chatRouter")

router = APIRouter(prefix="/ws/{company_domain}")  # 统一前缀


# 内存存储方案（生产环境建议使用Redis）
class ChatSessionManager:
    def __init__(self):
        self.sessions = {}
        self.expiration = 1800  # 30分钟过期

    def create_session(self) -> str:
        session_id = str(uuid4())  # 使用UUID替代时间戳
        self.sessions[session_id] = {
            "history": [],
            "created_at": time.time(),
            "authenticated": False
        }
        logger.info(f"Created new session with ID: {session_id}")
        return session_id

    def get_session(self, session_id: str) -> dict:
        session = self.sessions.get(session_id)
        if session and time.time() - session["created_at"] < self.expiration:
            logger.info(f"Session {session_id} retrieved")
            return session
        logger.info(f"Session {session_id} not found or expired, creating a new session")
        # 如果会话不存在或已过期，创建一个新的会话
        new_session_id = self.create_session()
        return self.sessions[new_session_id]

    def validate_session(self, session_id: str) -> bool:
        session = self.sessions.get(session_id)
        return session and (time.time() - session["created_at"] < self.expiration)

    def update_history(self, session_id: str, messages: list):
        if session := self.get_session(session_id):
            session["history"] = messages
            return True
        return False

    async def safe_update(self, session_id: str, messages: list):
        # This method can be used to safely update the session history asynchronously
        self.update_history(session_id, messages)

# 初始化会话管理器
session_manager = ChatSessionManager()

class ChatRequest(BaseModel):
    prompt: str
    max_length: int = Field(default=100, gt=10, lt=520)
    temperature: float = Field(default=0.5, ge=0.1, le=1.0)
    session_id: Optional[str] = None  # 新增会话ID字段

class ChatResponse(BaseModel):
    response: str 
    session_id: str  # 始终返回会话ID
    expires_in: int

async def get_session_id(request: Request) -> str:
    # 优先从Header获取
    session_id = request.headers.get("X-Session-ID")
    
    # 验证现有会话
    if session_id and session_manager.validate_session(session_id):
        logger.info(f"Valid session ID: {session_id}")
        return session_id
        
    # 创建新会话
    new_session_id = session_manager.create_session()
    logger.info(f"Created new session ID: {new_session_id}")
    return new_session_id

# Store threads and their stop signals
generation_threads = {}

class StopGenerationRequest(BaseModel):
    session_id: str

@router.post("/stopGeneration")
async def stopGeneration(
        company_domain: str,  # Add this parameter to capture the company domain
        request: StopGenerationRequest
):
    session_id = request.session_id
    # 处理逻辑
    if session_id in generation_threads:
        generation_threads[session_id]["stop_event"].set()
        generation_threads[session_id]["thread"].join()
        del generation_threads[session_id]
        return {"message": "Generation stopped", "session_id": session_id}
    else:
        raise HTTPException(status_code=404, detail="Session not found")
    
@router.websocket("/user")
async def user_websocket(websocket: WebSocket):
    user_id = await pool.add_user(websocket)
    try:
        while True:
            # Receive user messages and wrap them as JSON
            raw_data = await websocket.receive_text()
            message = {
                "type": "message",
                "content": raw_data,
                "user_id": user_id,
                "timestamp": int(time.time())
            }
            
            if connection := pool.active_connections.get(user_id):
                await connection["support"].send_json(message)
    except WebSocketDisconnect:
        print(f"User {user_id} has disconnected")
        pool.waiting_pool.pop(user_id, None)
        if connection := pool.active_connections.pop(user_id, None):
            await connection["support"].close()
        await pool._notify_supports()

@router.websocket("/support")
async def support_websocket(websocket: WebSocket):
    support_id = await pool.add_support(websocket)
    print(f"Support {support_id} has connected")
    try:
        while True:
            data = await websocket.receive_json()
            print(f"Received message from support {support_id}: {data}")
            
            if data["type"] == "accept":
                user_id = data["user_id"]
                print(f"Attempting to pair user {user_id} with support {support_id}")
                
                success = await pool.pair_connection(user_id, websocket)
                if not success:
                    await websocket.send_json({
                        "type": "error",
                        "message": "User has disconnected"
                    })
                    print(f"Pairing failed: User {user_id} has disconnected")
                    
            if data["type"] == "message":
                if conn := pool.active_connections.get(data["user_id"]):
                    # Add message forwarding logic
                    await conn["user"].send_text(data["content"])
                    print(f"Forwarded message to user {data['user_id']}: {data['content']}")
    except WebSocketDisconnect:
        print(f"Support {support_id} has disconnected")
        pool.supports.pop(support_id, None)
        for user_id, conn in list(pool.active_connections.items()):
            if conn["support"] == websocket:
                await conn["user"].close()
                pool.active_connections.pop(user_id)
                print(f"Closed connection for user {user_id} because support {support_id} has disconnected")

# ✅ 升级版 RAG 服务：支持 input + session_id + user_id，使用自定义 SQLite 存储管理对话记忆，兼容旧依赖结构



# === 自定义 SQLite 对话存储 ===
class SimpleSQLiteChatHistory:
    def __init__(self, session_id: str, db_path: str = "memory.db"):
        self.session_id = session_id
        self.db_path = db_path
        self._init_table()

    def _init_table(self):
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute('''CREATE TABLE IF NOT EXISTS messages (
                session_id TEXT,
                role TEXT,
                content TEXT
            )''')
            conn.commit()

    @property
    def messages(self):
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("SELECT role, content FROM messages WHERE session_id = ?", (self.session_id,))
            rows = c.fetchall()
            return [
                HumanMessage(content=content) if role == "user" else AIMessage(content=content)
                for role, content in rows
            ]

    def add_user_message(self, message: str):
        self._add("user", message)

    def add_ai_message(self, message: str):
        self._add("ai", message)

    def _add(self, role: str, message: str):
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)", (self.session_id, role, message))
            conn.commit()

    def clear(self):
        with sqlite3.connect(self.db_path) as conn:
            c = conn.cursor()
            c.execute("DELETE FROM messages WHERE session_id = ?", (self.session_id,))
            conn.commit()

# === 基础配置 ===
CHROMADB_DIRECTORY = "../localChroma_db"
CHROMADB_COLLECTION_NAME = "demo_cleaned"
PROMPT_TEMPLATE_TXT = os.environ.get("RAIL_CHAT_PROMPT_PATH", "../../prompt_template.txt")

def create_streaming_llm_pipeline(
    model_name,
    max_length=2048,
    max_new_tokens=2048,
    timeout=120
):
    tokenizer = AutoTokenizer.from_pretrained(model_name, trust_remote_code=True)

    quant_config = BitsAndBytesConfig(
        load_in_8bit=True,
    )
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        trust_remote_code=True,
        device_map="auto",  # Automatically map layers to available devices
        offload_buffers=True,       # Enable buffer offloading
        low_cpu_mem_usage=True,     # Reduce CPU memory usage
        attn_implementation='eager', # Use traditional attention mechanism
        torch_dtype="auto",         # Automatically use fp16
        quantization_config=quant_config,  # 取代 load_in_8bit/load_in_4bit

    )

    # Clear CUDA cache to free up memory
    torch.cuda.empty_cache()

    # Create streamer with a longer timeout
    streamer = TextIteratorStreamer(
        tokenizer,
        timeout=timeout,
        skip_prompt=True,
        skip_special_tokens=True
    )

    # Create a valid HuggingFace pipeline object with generate_kwargs
    pipe = pipeline(
        "text-generation",
        model=model,
        tokenizer=tokenizer,
        do_sample=False,           # ← greedy decoding
        num_beams=1,               # ← equivalent to greedy
        max_new_tokens=256,
        max_length=2048,
        repetition_penalty=1.15,
        no_repeat_ngram_size=3,
        early_stopping=False
    )

    return HuggingFacePipeline(pipeline=pipe)  # Return a valid HuggingFacePipeline object

model_name = "TinyLlama/TinyLlama-1.1B-Chat-v1.0"

chatModel = create_streaming_llm_pipeline(
    model_name,
    max_length =4096,
    max_new_tokens= 256,
    timeout=120
)

embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)

vectorstore = Chroma(
    persist_directory=CHROMADB_DIRECTORY,
    collection_name=CHROMADB_COLLECTION_NAME,
    embedding_function=embeddings,
)
retriever = vectorstore.as_retriever(search_type="mmr", search_kwargs={"k": 2})

with open(PROMPT_TEMPLATE_TXT, "r", encoding="utf-8") as f:
    prompt_text = f.read().replace("{question}", "{input}")
prompt_template = ChatPromptTemplate.from_template(prompt_text)

wrapped_retriever = RunnableLambda(lambda x: retriever.invoke(x["input"]))
combine_chain = RunnableLambda(lambda x: {
    "context": format_docs(x["context"], x["input"]),
    "input": x["input"]
}) | prompt_template | chatModel

chain = create_retrieval_chain(retriever=wrapped_retriever, combine_docs_chain=combine_chain)

@router.post("/v1/chat/completions")
async def chat(req: ChatRequest):
    try:
        session_id = req.session_id
        user_input = req.prompt.strip()
        logger.info(f"Received input: {user_input}")

        # Initialize tokenizer
        tokenizer = AutoTokenizer.from_pretrained(model_name, trust_remote_code=True)

        # Step 1: Initialize session and history
        memory = SimpleSQLiteChatHistory(session_id=f"{session_id}")
        history = memory.messages[-3:]
        memory_text = "\n".join([f"{m.type}: {m.content}" for m in history])

        memory.add_user_message(user_input)

        # Log token usage for input and context
        input_token_count = len(tokenizer(user_input)["input_ids"])
        context_token_count = len(tokenizer(memory_text)["input_ids"])
        logger.info(f"Input token count: {input_token_count}")
        logger.info(f"Context token count: {context_token_count}")

        async def stream(tokenizer):
            chunk_id = f"chatcmpl-{uuid.uuid4().hex}"
            full_result = ""

            # Log initial state
            logger.info("Starting stream function...")
            logger.info(f"Chunk ID: {chunk_id}")
            logger.info(f"Memory text: {memory_text}")
            logger.info(f"User input: {user_input}")

            start_time = time.time()  # Start timing

            try:
                # Stream processing
                logger.info("Starting chain stream...")
                for chunk in chain.stream({"input": user_input, "context": memory_text}):
                    logger.debug(f"Received chunk: {chunk}")
                    if isinstance(chunk, dict) and "answer" in chunk:
                        answer = chunk["answer"]
                        if answer:
                            full_result += answer
                            logger.info(f"Appending answer: {answer}")
                            chunk_data = {
                                "id": chunk_id,
                                "object": "chat.completion.chunk",
                                "created": int(time.time()),
                                "choices": [{
                                    "index": 0,
                                    "delta": {"content": answer},
                                    "finish_reason": None
                                }]
                            }
                            yield f"{json.dumps(chunk_data)}\n"
                            logger.info(f"Yielded chunk data: {chunk_data}")

                # Finalize response
                logger.info("Finalizing response...")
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
                logger.info("Stream function completed successfully.")

                # Log output token count and processing time
                output_token_count = len(tokenizer(full_result)["input_ids"])
                logger.info(f"Output token count: {output_token_count}")
                logger.info(f"Processing time: {time.time() - start_time:.2f} seconds")

            except Exception as e:
                logger.error(f"Error during stream processing: {e}")
                raise

        return StreamingResponse(stream(tokenizer), media_type="text/event-stream")

    except Exception as e:
        logger.error(f"处理失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))
