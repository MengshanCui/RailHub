# migrations/utils.py
from alembic import command
from alembic.config import Config
from app.core.database import tenant_db
import asyncio

async def run_migrations(company_domain: str):
    # 动态配置alembic
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option(
        "sqlalchemy.url", 
        f"sqlite+aiosqlite:///dbs/{company_domain}.db"
    )
    
    # 异步执行迁移
    def _run_upgrade():
        command.upgrade(alembic_cfg, "head")
    
    await asyncio.to_thread(_run_upgrade)

# 初始化新租户
async def init_tenant(company_domain: str):
    await run_migrations(company_domain)