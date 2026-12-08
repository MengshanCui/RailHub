from fastapi import HTTPException, status, Depends
from fastapi.security import OAuth2PasswordBearer
from beanie import PydanticObjectId
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo.errors import DuplicateKeyError
from app.mongodb_models.user import MongoUser, UserLogin, TokenResponse  # Import TokenResponse
from app.schemas.auth import RegisterRequest, RegisterResponse  # Keep original DTOs
from app.core.config import settings
from app.core.security import get_password_hash, generate_token
from typing import Optional
from motor.motor_asyncio import AsyncIOMotorDatabase
import logging
logger = logging.getLogger("userService")
from datetime import datetime, timedelta
from jose import JWTError, jwt
from dotenv import load_dotenv

from app.utils.dependencies import get_auth_service, get_tenant_db
import os

load_dotenv()  # Load environment variables from a .env file

SECRET_KEY = settings.SECRET_KEY
ALGORITHM = "HS256"

class UserService:
    def __init__(self, mongo_client: AsyncIOMotorClient):
        self.mongo_client = mongo_client

    async def register_user(
        self,
        company_domain: str,
        user_data: RegisterRequest,
        mongo_db: Optional[AsyncIOMotorDatabase] = None
    ) -> RegisterResponse:
        """
        MongoDB version of user registration
        - Each tenant uses a separate database
        - Relies on MongoDB unique indexes to ensure data uniqueness
        - Uses MongoDB multi-document transactions (requires replica set support)
        """
        db = mongo_db if mongo_db is not None else await get_tenant_db(company_domain)
        logger.debug(f"Using database: {db.name}")
        # Get tenant-specific database
        db = self.mongo_client[f"tenant_{company_domain}"]
        users_collection = db.users
        
        async with await self.mongo_client.start_session() as session:
            try:
                # Start transaction (requires MongoDB replica set)
                async with session.start_transaction():
                    # Check email uniqueness
                    if await users_collection.find_one(
                        {"email": user_data.email},
                        session=session
                    ):
                        raise HTTPException(409, "This email is already registered")

                    # Create user document
                    user = MongoUser(
                        username=user_data.username,
                        email=user_data.email,
                        password_hash=get_password_hash(user_data.password),
                        is_active=True,
                        company_domain=company_domain
                    )

                    # Insert document
                    result = await users_collection.insert_one(
                        user.dict(),
                        session=session
                    )
                    
                    # Retrieve full document (optional)
                    created_user = await users_collection.find_one(
                        {"_id": result.inserted_id},
                        session=session
                    )
                    
                    # Generate response
                    return RegisterResponse(
                        token=generate_token(str(result.inserted_id)),
                        user=created_user
                    )

            except DuplicateKeyError as e:
                # Unique index conflict (last line of defense)
                await session.abort_transaction()
                raise HTTPException(409, "Username or email is already in use") from e

            except HTTPException:
                await session.abort_transaction()
                raise

            except Exception as e:
                await session.abort_transaction()
                logger.error(f"Registration failed: {str(e)}")
                raise HTTPException(500, "Internal server error")
                
    @staticmethod
    async def authenticate_user(self, login_data: UserLogin) -> MongoUser:
        user = await UserService.get_by_email(login_data.email)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials"
            )
        if not user.verify_password(login_data.password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials"
            )
        return user

    @staticmethod
    def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
        to_encode = data.copy()
        logger.debug(f"🔐 Token data: {data}")
        if expires_delta:
            expire = datetime.utcnow() + expires_delta
        else:
            expire = datetime.utcnow() + timedelta(minutes=15)
        to_encode.update({"exp": expire})
        encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
        return encoded_jwt
    
    oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

    @staticmethod
    async def get_current_user(token: str) -> dict:
        logger.debug("[get_current_user] Starting token validation...")
        credentials_exception = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
        try:
            # Decode the JWT token
            logger.debug(f"[get_current_user] Decoding token: {token}")
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            logger.debug(f"[get_current_user] Decoded payload: {payload}")

            # Extract the email and company_domain from the token
            email: str = payload.get("email")
            if email is None:
                logger.warning("[get_current_user] Token payload does not contain 'email'")
                raise credentials_exception
            logger.debug(f"[get_current_user] Extracted email from token: {email}")

            company_domain: str = payload.get("company_domain")
            if company_domain is None:
                logger.warning("[get_current_user] Token payload does not contain 'company_domain'")
                raise credentials_exception
            logger.debug(f"[get_current_user] Extracted company_domain from token: {company_domain}")

        except JWTError as e:
            logger.error(f"[get_current_user] JWT decoding failed: {e}")
            raise credentials_exception

        # Fetch the user from the database
        logger.debug(f"[get_current_user] Fetching user from database with email: {email} in company_domain: {company_domain}")
        user = await UserService.get_by_email(email, company_domain)
        if user is None:
            logger.warning(f"[get_current_user] No user found with email: {email} in company_domain: {company_domain}")
            raise credentials_exception

        # Log the user details
        logger.debug(f"[get_current_user] User found: {user['username']} (ID: {user['id']}) in company_domain: {company_domain}")

        # Return user details
        return {
            "username": user["username"],  # Directly access document fields
            "email": user["email"],
            "id": user["id"]  # Convert MongoDB ObjectId to string
        }
    
    async def get_by_email(
        email: str,
        company_domain: str,
        mongo_db: Optional[AsyncIOMotorDatabase] = None
    ) -> Optional[dict]:
        """
        通过邮箱查询用户
        :param email: 用户邮箱
        :param company_domain: 企业域名（用于多租户隔离）
        :param mongo_db: 可选的数据库连接（默认使用默认连接）
        :return: 用户字典数据 或 None
        """
        # 如果没有传入数据库连接，使用默认连接
        db = mongo_db if mongo_db is not None else await get_tenant_db(company_domain)
        
        try:
            logger.debug(f"[get_by_email] Querying user with email: {email} in company_domain: {company_domain}")
            
            # 执行异步查询
            user = await db.users.find_one({
                "email": email,
                "company_domain": company_domain
            })
            
            if user:
                logger.debug(f"[get_by_email] User found in company_domain: {company_domain}: {user}")
                # 将 MongoDB 的 ObjectId 转为字符串
                user["id"] = str(user["_id"])
                del user["_id"]  # 移除原始 ObjectId
                return user
            else:
                logger.debug(f"[get_by_email] No user found with email: {email} in company_domain: {company_domain}")
                return None
        
        except Exception as e:
            logger.error(f"[get_by_email] Error querying user by email: {email} in company_domain: {company_domain}: {e}")
            return None



