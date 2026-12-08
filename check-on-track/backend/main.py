from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from transformers import AutoTokenizer, AutoModelForCausalLM
import torch
from fastapi.responses import JSONResponse

# uvicorn main:app --reload

# docker-compose -f milvus-standalone-docker-compose.yml up -d
# docker-compose -f milvus-standalone-docker-compose.yml ps

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.modules.route.authRouter import router as auth_router
from app.modules.route.fileRouter import router as file_router
from app.mongodb_models.userRoute import userRouter  # Import userRouter
from app.mongodb_models.mongodb import mongodb  # Import mongodb
import os
from app.utils.middleware import tenant_middleware, websocket_tenant_middleware
from app.modules.route.chatRouter import router as chat_router
import logging

app = FastAPI(title="知识库管理系统")

# 配置日志记录器
logging.basicConfig(
    level=logging.DEBUG,  # 设置日志级别
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler()  # 将日志输出到控制台
    ]
)

logging.getLogger("pymongo").setLevel(logging.WARNING)


# 初始化MongoDB连接
@app.on_event("startup")
async def startup_db_client():
    await mongodb.connect(
        uri=settings.MONGO_URI,
        db_name=settings.DATABASE_NAME
    )

@app.on_event("shutdown")
async def shutdown_db_client():
    await mongodb.close()

# 注册中间件

# 注册HTTP中间件
app.middleware("http")(tenant_middleware)
# app.add_middleware(WebsocketMiddleware)

origins = [
    "http://localhost:3000",
]

if os.getenv("ENV") == "production":
    origins = [
        "https://your-prod-domain.com",
        "https://www.your-prod-domain.com"
    ]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

app.add_websocket_route("/ws", websocket_tenant_middleware)

# 包含路由
app.include_router(auth_router)
app.include_router(file_router)
app.include_router(userRouter, tags=["user"], prefix="/user")  # Include userRouter
app.include_router(chat_router)

# 静态文件服务
@app.get("/")
def root():
    return {"message": "知识库管理系统 API"}


