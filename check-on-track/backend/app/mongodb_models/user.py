# app/mongodb_models/user.py
from beanie import Document, Indexed
from pydantic import BaseModel, Field
from typing import Annotated, Optional, List
from uuid import uuid4
from app.models.pyobjectid import PyObjectId  # 假设这是自定义的 ObjectId 类型
from bson import ObjectId  # Import custom ObjectId type

class UserLogin(BaseModel):
    email: str
    password: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str

class MongoUser(BaseModel):
    """MongoDB 用户模型（避免与 SQL 模型命名冲突）"""
    id: PyObjectId = Field(default_factory=PyObjectId, alias="_id")  # 关键点：设置别名
    username: str
    email: str
    password_hash: str
    is_active: bool = True
    company_domain: str

    class Config:
        populate_by_name = True  # Allow population by field name or alias
        json_encoders = {ObjectId: str}        # Set JSON encoder for ObjectId

class UserSchema(BaseModel):
    username: str
    email: str
    password: str
    is_active: Optional[bool] = True
    company_domain: str

class UpdateUserModel(BaseModel):
    username: Optional[str]
    email: Optional[str]
    password: Optional[str]
    is_active: Optional[bool]
    company_domain: Optional[str]

class ResponseModel(BaseModel):
    data: Optional[dict]
    message: str
    code: int

    def __init__(self, data: dict, message: str, code: int = 200):
        super().__init__(data=data, message=message, code=code)

class ErrorResponseModel(BaseModel):
    error: str
    code: int
    message: str

    def __init__(self, error: str, code: int, message: str):
        super().__init__(error=error, code=code, message=message)