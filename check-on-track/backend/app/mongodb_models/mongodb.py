from motor.motor_asyncio import AsyncIOMotorClient
from contextlib import asynccontextmanager

class MongoDB:
    def __init__(self):
        self.client = None
        self.db_name = None

    async def connect(self, uri: str, db_name: str):
        self.client = AsyncIOMotorClient(uri)
        self.db_name = db_name
        try:
            await self.client.admin.command('ping')
            print("✅ MongoDB 连接成功")
        except Exception as e:
            print(f"❌ MongoDB 连接失败: {e}")
            raise

    async def close(self):
        if self.client:
            self.client.close()
            print("🗑️ MongoDB 连接已关闭")

    @asynccontextmanager
    async def get_db(self, company_domain: str):
        if not self.client:
            raise RuntimeError("MongoDB 未初始化")
        yield self.client[f"tenant_{company_domain}"]

mongodb = MongoDB()