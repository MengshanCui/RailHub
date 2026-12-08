from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker, AsyncEngine
from sqlalchemy.orm import declarative_base
from typing import AsyncGenerator, Dict
from contextlib import asynccontextmanager
import os
from app.core.config import settings
from fastapi import Path
from fastapi import FastAPI
import logging
logger = logging.getLogger(__name__)

DATABASE_URL = settings.DATABASE_URL

async def create_all_tables(engine: AsyncEngine):
    logger.info("开始创建数据库表")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("✅ 数据库表创建成功")
    except Exception as e:
        logger.error(f"❌ 创建表失败: {str(e)}")
        raise


# 创建异步引擎
engine = create_async_engine(
    DATABASE_URL,
    echo=True,  # 开启日志输出，生产环境建议关闭
    future=True  # 使用SQLAlchemy 2.0 API
)

# 创建异步会话工厂
async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,  # 提交后不使实例过期
    autoflush=False
)

# 基础配置
class TenantDatabaseManager:
    def __init__(self):
        self.engines: Dict[str, async_sessionmaker] = {}
        self.base = declarative_base()

    def get_engine(self, company_domain: str):
        """动态获取租户数据库引擎"""
        if company_domain not in self.engines:
            # 确保数据库目录存在
            os.makedirs("dbs", exist_ok=True)
            
            # 动态创建数据库引擎
            database_url = f"sqlite+aiosqlite:///dbs/{company_domain}.db"
            engine = create_async_engine(
                database_url,
                echo=True,
                connect_args={"check_same_thread": False}
            )
            
            # 创建会话工厂并缓存
            self.engines[company_domain] = async_sessionmaker(
                bind=engine,
                class_=AsyncSession,
                expire_on_commit=False,
                autoflush=False
            )
        return self.engines[company_domain]

# 全局实例
tenant_db = TenantDatabaseManager()
Base = tenant_db.base

@asynccontextmanager
async def get_db(company_domain: str) -> AsyncGenerator[AsyncSession, None]:
    """
    获取异步数据库会话的上下文管理器
    使用示例：
    async with get_db() as session:
        await session.execute(...)
    """
    session_maker = tenant_db.get_engine(company_domain)
    session = session_maker()
    try:
        yield session
        await session.commit()  # 正常执行完成后提交事务
    except Exception:
        await session.rollback()  # 发生异常时回滚事务
        raise
    finally:
        await session.close()  # 确保会话最终关闭

async def get_db_with_domain(company_domain: str = Path(..., regex=settings.DOMAIN_REGEX)) -> AsyncSession:
    async with get_db(company_domain) as session:
        yield session