# app/models/user.py
from sqlalchemy import Column, String, Boolean, Index
from app.core.database import Base  # 使用分库方案中的统一Base类

class User(Base):
    __tablename__ = "users"
    
    # 主键结构优化（包含租户标识）
    id = Column(String(36), primary_key=True)  # UUID格式
    username = Column(String(50))  # 移除unique约束（由应用层保证）
    email = Column(String(100))    # 移除unique约束
    password_hash = Column(String(128))
    is_active = Column(Boolean, default=True)
    company_domain = Column(String(50))  # 添加 company_domain 字段

    
    # 不再需要外键关联（分库后物理隔离）
    # 新增索引优化查询
    __table_args__ = (
        Index('idx_username', 'username'),  # 单库内用户名查询
        Index('idx_email', 'email')         # 单库内邮箱查询
    )