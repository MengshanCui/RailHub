# app/database/mongodb.py
import os
from motor.motor_asyncio import AsyncIOMotorClient
from beanie import init_beanie
from app.models.user import User  # 数据模型

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")
DB_NAME = os.getenv("MONGO_DB", "fastapi_app")

async def init_mongo():
    # 创建异步客户端
    client = AsyncIOMotorClient(MONGO_URI)
    
    # 初始化 Beanie ODM
    await init_beanie(
        database=client[DB_NAME],
        document_models=[User]  # 注册所有文档模型
    )
    return client