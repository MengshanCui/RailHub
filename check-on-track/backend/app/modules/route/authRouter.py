# routes/auth.py

from fastapi import APIRouter, Depends, HTTPException, status, Path, Request, Header
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session
from typing import Annotated, List
from sqlalchemy.ext.asyncio import AsyncSession
from motor.motor_asyncio import AsyncIOMotorDatabase
from jose import JWTError, jwt

# Internal imports
from app.core.database import get_db, get_db_with_domain
from app.schemas.auth import Token, UserCreate, UserResponse, UserUpdate, RegisterRequest, RegisterResponse, LoginRequest, LoginResponse, UserRecord, UserRecordListResponse
from app.services.auth import AuthService
from app.models.user import User
from app.core.config import settings
from app.utils.dependencies import get_auth_service, get_tenant_db
from app.core.security import get_password_hash, verify_password, generate_token, create_access_token
from app.mongodb_models.user import MongoUser
from app.mongodb_models.userService import UserService
from pymongo.errors import DuplicateKeyError
from pydantic import ValidationError
import traceback
import logging

logger = logging.getLogger("authRouter")

# Initialize router instance
router = APIRouter(prefix="/{company_domain}")  # Unified prefix

@router.post(
    "/auth/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        201: {"description": "User registered successfully"},
        409: {"description": "Email or username already registered"},
        422: {"description": "Request validation error"},
        500: {"description": "Internal server error"}
    }
)
async def register_user(
    user_data: RegisterRequest,
    company_domain: str = Path(..., regex=settings.DOMAIN_REGEX),
    db: AsyncIOMotorDatabase = Depends(get_tenant_db),  # Modify dependency
    service: AuthService = Depends(get_auth_service)
):
    """User registration endpoint based on MongoDB"""
    logger.debug(f"[Register] Endpoint hit - Domain: {company_domain}")
    logger.debug(f"[Register] Payload: {user_data.dict()}")
    
    try:
        response = await service.register_user(
            db=db,  # Directly pass the database instance
            company_domain=company_domain,
            user_data=user_data
        )
        logger.info(f"[Register Success] User: {response.user.email}")
        return response

    except DuplicateKeyError as e:
        logger.warning(f"[Register Conflict] {str(e)}")
        raise HTTPException(
            status_code=409,
            detail="Email or username already registered"
        )

    except ValidationError as e:
        logger.error(f"[Register Validation Error] {str(e)}")
        raise HTTPException(
            status_code=422,
            detail=e.errors()
        )

    except HTTPException as e:
        # Directly pass HTTP exception
        logger.error(f"HTTPException: {e.detail}")
        raise e

    except Exception as e:
        logger.critical(f"[Register Error] {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Internal server error"
        )

@router.post("/auth/login", response_model=LoginResponse)
async def login_user(
    login_data: LoginRequest,
    company_domain: str = Path(..., regex=settings.DOMAIN_REGEX),
    db: AsyncIOMotorDatabase = Depends(get_tenant_db),  # Modify dependency
    service: AuthService = Depends(get_auth_service)
):
    """
    User login endpoint
    """
    logger.debug(f"[Login] Endpoint hit - Domain: {company_domain}")
    logger.debug(f"[Login] Payload: {login_data.dict()}")

    try:
        login_data.company_domain = company_domain  # Set company_domain
        token_str = await service.login_user(db, login_data)
        logger.info(f"[Login Success] User: {login_data.email}")

        user = await UserService.get_current_user(token_str)
        logger.debug(f"[Login Success] User details: {user}")

        return LoginResponse(token=token_str, username = user["username"])
    
    except HTTPException as e:
        if e.status_code == 401:
            logger.warning(f"[Login Failed] Invalid credentials for user: {login_data.email}")
        raise e
    except Exception as e:
        logger.error(f"[Login Error] {traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Login failed")
    
@router.get("/users", response_model=UserRecordListResponse)
async def get_users(
    company_domain: str = Path(..., regex=settings.DOMAIN_REGEX),
    db: AsyncIOMotorDatabase = Depends(get_tenant_db),  # 获取指定租户的数据库
    service: AuthService = Depends(get_auth_service)

):
    """
    获取指定 company_domain 下的所有用户的 username 和 email
    """
    logger.debug(f"[Get Users] Endpoint hit - Domain: {company_domain}")

    try:
        # 调用服务层方法获取用户列表
        users = await service.get_users_by_domain(db, company_domain)
        logger.info(f"[Get Users Success] Retrieved {len(users)} users for domain: {company_domain}")
        logger.debug(f"[Get Users Success] Users: {users}")
        return {"data": users, "message": "Success"}

    except Exception as e:
        logger.error(f"[Get Users Error] {traceback.format_exc()}")
        raise HTTPException(
            status_code=500,
            detail="Failed to fetch users"
        )

@router.get("/verify-token", status_code=status.HTTP_200_OK)
async def verify_token(
    authorization: str = Header(..., description="JWT token")
):
    """
    Verify the validity of the JWT token
    """
    logger.debug(f"🛣 Original path segments: ['verify-token']")
    logger.debug(f"🔍 Filtered path segments: ['verify-token']")
    logger.debug(f"🏷 Candidate domain: verify-token")

    try:
        token = authorization.split(" ")[1]
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        logger.info(f"✅ Domain verification passed: {payload.get('sub')}")
        return {"message": "Token is valid", "user": payload.get("sub")}
    except JWTError as e:
        logger.error(f"Token verification failed: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token is invalid"
        )