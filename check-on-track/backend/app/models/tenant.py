# models/tenant.py
from sqlalchemy import Column, Integer, String, Boolean, DateTime
from sqlalchemy.orm import relationship
from datetime import datetime

from app.core.database import Base

# 删除原Tenant模型（租户信息移至独立管理）
# 新增租户元数据模型（可选，用于集中管理）
class Tenant(Base):
    __tablename__ = "tenant_info"  # 存储在独立管理数据库
    __bind_key__ = "management"    # SQLAlchemy多数据库绑定
    
    domain = Column(String(50), primary_key=True)
    display_name = Column(String(100))
    created_at = Column(DateTime, default=datetime.utcnow)