from fastapi import Depends, HTTPException, Header, Path, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.database import get_db
from app.models.tenant import Tenant  # 假设有 Tenant 模型
from app.core.config import settings
from app.services.auth import AuthService
from app.mongodb_models.mongodb import mongodb
import re
import logging
from pymongo.database import Database  # Import Database from pymongo

logger = logging.getLogger("dependencies")

async def get_current_tenant(
    x_tenant_id: int = Header(..., title="租户ID"),
    db: AsyncSession = Depends(get_db)  # 使用异步会话
) -> int:
    """验证租户有效性（异步版本）"""
    # 异步查询方式
    result = await db.execute(
        select(Tenant)
        .where(Tenant.id == x_tenant_id)
    )
    tenant = result.scalars().first()
    
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="租户不存在"
        )
    
    if not tenant.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="租户已被禁用"
        )
    
    return tenant.id

def get_auth_service() -> AuthService:
    """正确的依赖注入"""
    return AuthService()  # 无参初始化

def verify_company_domain(domain: str) -> str:
    """验证公司域名格式（强化版）"""
    # 检查正则表达式是否加载
    if not hasattr(settings, "DOMAIN_REGEX"):
        raise ImportError("配置中缺失 DOMAIN_REGEX 定义")
    
    # 使用完整匹配
    if not re.fullmatch(settings.DOMAIN_REGEX, domain):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"无效的公司域名格式: {domain}（允许格式：{settings.DOMAIN_REGEX}）"
        )
    return domain

async def get_tenant_db(
    company_domain: str = Path(..., regex=settings.DOMAIN_REGEX)
) -> Database:
    """获取租户数据库实例（带连接检查）"""
    if not mongodb.client:
        raise HTTPException(
            status_code=503,
            detail="数据库未就绪"
        )

    async with mongodb.get_db(company_domain) as db:
        # 初始化索引（示例）
        await db.users.create_index([("email", 1)], unique=True)
        return db