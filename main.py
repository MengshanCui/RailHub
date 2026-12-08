# ✅ 改造后的完整版本：支持 input + session_id 多轮对话记忆 + RAG + rerank + streaming

import os
import json
import time
import uuid
import asyncio
import logging
from pathlib import Path
from fastapi import FastAPI, Request, UploadFile, File, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_chroma import Chroma
from langchain.chains import create_retrieval_chain
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda
from agent_harness.web import create_harness_router
import uvicorn

# === 日志配置 ===
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# === FastAPI 初始化 ===
app = FastAPI()
app.include_router(create_harness_router(Path(__file__).resolve().parent / "experiments/local/web-runs"))

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["POST"],
    allow_headers=["*"],
)

# === 向量库、模型、Prompt 初始化 ===
CHROMADB_DIRECTORY = os.environ.get("CHROMADB_DIRECTORY", "chromaDB")
CHROMADB_COLLECTION_NAME = os.environ.get("CHROMADB_COLLECTION_NAME", "demo_cleaned")
PROMPT_TEMPLATE_TXT = "prompt_template.txt"

_model_base = os.environ.get("OPENAI_API_BASE", "")
_model_key = os.environ.get("OPENAI_API_KEY", "")
_embed_key = os.environ.get("OPENAI_EMBEDDING_API_KEY", _model_key)
chain = None
if _model_key:
    from mainReranker import format_docs

    model = ChatOpenAI(
        base_url=_model_base or "https://api.openai.com/v1",
        api_key=_model_key,
        model=os.environ.get("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
    )
    embeddings = OpenAIEmbeddings(
        base_url=os.environ.get("OPENAI_EMBEDDING_API_BASE") or _model_base or "https://api.openai.com/v1",
        api_key=_embed_key,
        model=os.environ.get("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
        check_embedding_ctx_length=False,
    )
    vectorstore = Chroma(
        persist_directory=CHROMADB_DIRECTORY,
        collection_name=CHROMADB_COLLECTION_NAME,
        embedding_function=embeddings,
    )
    retriever = vectorstore.as_retriever(search_type="mmr", search_kwargs={"k": 3})

    with open(PROMPT_TEMPLATE_TXT, "r", encoding="utf-8") as f:
        prompt_text = f.read().replace("{question}", "{input}")
    prompt_template = ChatPromptTemplate.from_template(prompt_text)

    wrapped_retriever = RunnableLambda(lambda x: retriever.invoke(x["input"]))
    combine_chain = RunnableLambda(lambda x: {
        "context": format_docs(x["context"], x["input"]),
        "input": x["input"],
    }) | prompt_template | model
    chain = create_retrieval_chain(retriever=wrapped_retriever, combine_docs_chain=combine_chain)

# === Memory 缓存路径 ===
SESSION_MEMORY_DIR = "./session_memory"
os.makedirs(SESSION_MEMORY_DIR, exist_ok=True)

def get_session_path(session_id):
    return os.path.join(SESSION_MEMORY_DIR, f"{session_id}.json")

def load_session(session_id):
    path = get_session_path(session_id)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_session(session_id, history):
    path = get_session_path(session_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

# === 文件上传 ===
UPLOAD_DIRECTORY = "input"
os.makedirs(UPLOAD_DIRECTORY, exist_ok=True)

@app.post("/api/files/input")
async def upload_file(file: UploadFile = File(...)):
    try:
        file_path = os.path.join(UPLOAD_DIRECTORY, file.filename)
        with open(file_path, "wb") as f:
            f.write(await file.read())
        return JSONResponse(content={"message": "上传成功", "filename": file.filename})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"上传失败: {str(e)}")

# === 请求体结构 ===
class ChatRequest(BaseModel):
    input: str
    session_id: str
    stream: Optional[bool] = False

# === 响应格式优化 ===
def format_response(text: str) -> str:
    import re
    paragraphs = re.split(r'\n{2,}', text)
    formatted = []
    for para in paragraphs:
        if '```' in para:
            parts = para.split('```')
            for i, part in enumerate(parts):
                if i % 2 == 1:
                    parts[i] = f"\n```\n{part.strip()}\n```\n"
            para = ''.join(parts)
        else:
            para = para.replace('. ', '.\n')
        formatted.append(para.strip())
    return '\n\n'.join(formatted)

# === 主对话接口 ===
@app.post("/v1/chat/completions")
async def chat(req: ChatRequest):
    if chain is None:
        raise HTTPException(503, "Set OPENAI_API_KEY to enable Ask RailHub.")
    try:
        session_id = req.session_id
        user_input = req.input.strip()
        history = load_session(session_id)

        # 拼历史作为上下文
        history.append({"role": "user", "content": user_input})
        memory_text = "\n".join([f"{m['role']}: {m['content']}" for m in history[-6:]])  # 控制上下文轮数

        result = chain.invoke({"input": memory_text})
        history.append({"role": "assistant", "content": str(result)})
        save_session(session_id, history)
        formatted = result["answer"].content
        # formatted = format_response(str(result))

        if req.stream:
            async def stream():
                chunk_id = f"chatcmpl-{uuid.uuid4().hex}"
                for line in formatted.split('\n'):
                    chunk = {
                        "id": chunk_id,
                        "object": "chat.completion.chunk",
                        "created": int(time.time()),
                        "choices": [{
                            "index": 0,
                            "delta": {"content": line + '\n'},
                            "finish_reason": None
                        }]
                    }
                    yield f"{json.dumps(chunk)}\n"
                    await asyncio.sleep(0.2)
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

        return JSONResponse(content={"message": formatted})

    except Exception as e:
        logger.error(f"处理失败: {e}")
        raise HTTPException(status_code=500, detail=str(e))


frontend_dist = Path(__file__).resolve().parent / "frontend" / "dist"
frontend_index = frontend_dist / "index.html"

if frontend_index.is_file():
    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="frontend-assets")

    async def serve_frontend():
        return FileResponse(frontend_index, headers={"Cache-Control": "no-cache"})

    for path in (
        "/", "/news", "/research", "/members", "/teaching", "/publications",
        "/resources", "/chat", "/harness",
    ):
        app.add_api_route(
            path, serve_frontend, methods=["GET", "HEAD"], include_in_schema=False,
        )


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=4000)
