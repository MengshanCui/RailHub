# app/utils/converter.py
from app.models.user import User  # 确保这行存在

def user_to_response(user: User) -> dict:
    """将用户对象转换为响应字典"""
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "is_active": user.is_active
    }