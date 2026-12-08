from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional, List
import re

class Token(BaseModel):
    """JWT令牌响应模型"""
    access_token: str = Field(
        ...,
        example="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
        description="JWT访问令牌"
    )
    token_type: str = Field(
        default="bearer",
        example="bearer",
        description="令牌类型（固定值）"
    )

class UserUpdate(BaseModel):
    username: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = None

class UserCreate(BaseModel):
    """用户注册请求模型（增强验证）"""
    username: str = Field(
        ...,
        min_length=3,
        max_length=50,
        pattern=r"^[a-zA-Z0-9_]+$",
        example="john_doe",
        description="用户名（3-50字符，仅允许字母、数字和下划线）"
    )
    password: str = Field(
        ...,
        min_length=8,
        max_length=100,
        example="SecurePass123!",
        description="密码（8-100位，需包含大小写字母和数字）"
    )
    email: EmailStr = Field(
        ...,
        example="user@example.com",
        description="有效邮箱地址"
    )

class RegisterBase(BaseModel):
    username: str
    email: EmailStr
    password: str

    @field_validator('username')
    def validate_username(cls, v):
        if not re.match(r'^[a-zA-Z0-9_-]{3,20}$', v):
            raise ValueError('用户名应为3-20位字母、数字或_-组合')
        return v.strip()

    @field_validator('password')
    def validate_password(cls, v):
        if not re.match(r'^(?=.*[A-Za-z])(?=.*\d)[A-Za-z\d]{8,}$', v):
            raise ValueError('密码需至少8位且包含字母和数字')
        return v

class RegisterRequest(RegisterBase):
    company_name: str  # 新增必填字段

class UserResponse(BaseModel):
    id: str
    username: str
    email: str
    company_domain: str
    is_active: bool

class UserRecord(BaseModel):
    id: str
    username: str
    email: str
    company_domain: str

class UserRecordListResponse(BaseModel):
    data: List[UserRecord]  # 使用已有的 UserResponse 模型
    message: str

class RegisterResponse(BaseModel):
    token: str
    user: UserResponse  # Ensure this field is defined to accept a UserResponse object

class LoginResponse(BaseModel):
    token: str
    username: str

class PasswordResetRequest(BaseModel):
    """密码重置请求模型"""
    email: EmailStr = Field(
        ...,
        example="user@example.com",
        description="账户注册邮箱"
    )

class PasswordResetConfirm(BaseModel):
    """密码重置确认模型（高安全性）"""
    token: str = Field(
        ...,
        min_length=64,
        example="e9c8b7...64位哈希值",
        description="64字符以上的安全令牌"
    )
    new_password: str = Field(
        ...,
        min_length=8,
        max_length=100,
        example="NewSecurePass123!",
        description="新密码（需包含大小写字母、数字和特殊符号）"
    )

class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    company_domain: str  # Ensure this field is included