# app/services/auth.py
from typing import Optional
from pymongo.errors import DuplicateKeyError
from fastapi import HTTPException, status
from app.schemas.auth import RegisterRequest, RegisterResponse, UserResponse, LoginRequest, LoginResponse, UserRecord
from app.core.security import get_password_hash, verify_password, generate_token, create_access_token
from motor.motor_asyncio import AsyncIOMotorDatabase
from datetime import datetime
from typing import List
import traceback
import logging

logger = logging.getLogger(__name__)

class AuthService:
    def __init__(self):
        """Stateless service, no initialization parameters required"""
        pass

    async def register_user(
        self,
        db: AsyncIOMotorDatabase,
        company_domain: str,
        user_data: RegisterRequest
    ) -> RegisterResponse:
        try:
            # Modified existence check (added company_domain validation)
            existing_user = await db.users.find_one({
                "email": user_data.email.lower().strip(),
                "company_domain": company_domain
            })
            if existing_user:
                # Log the user information found in the database
                logger.info(f"Existing user found: {existing_user}")
                # Directly return a 409 error, do not proceed further
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This email is already registered"
                )

            # Create a user document (including necessary fields)
            user_doc = {
                "username": user_data.username,
                "email": user_data.email.lower().strip(),
                "password_hash": get_password_hash(user_data.password),
                "company_domain": company_domain,
                "is_active": True,
                "created_at": datetime.utcnow()
            }

            # Insert the document
            result = await db.users.insert_one(user_doc)
            
            # Add the generated ID to the document
            user_doc["_id"] = str(result.inserted_id)
            
            # Remove sensitive fields
            user_doc.pop("password_hash", None)

            return RegisterResponse(
                token=generate_token(user_doc),
                user=UserResponse(
                    id=user_doc["_id"],
                    username=user_doc["username"],
                    email=user_doc["email"],
                    is_active=user_doc["is_active"],
                    company_domain=user_doc["company_domain"]
                )
            )
        except HTTPException as e:
            # Directly propagate HTTP exceptions
            logger.error(f"HTTPException: {e.detail}")
            raise e
        except DuplicateKeyError as e:
            # Handle unique key conflicts
            error_field = self._parse_duplicate_error(e)
            logger.error(f"DuplicateKeyError: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"{error_field} is already registered"
            )
        except Exception as e:
            # Only return a 500 error for other unknown exceptions
            logger.error(f"Registration failed: {str(e)}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Internal system error"
            )

    async def login_user(
        self,
        db: AsyncIOMotorDatabase,
        login_data: LoginRequest
    ) -> str:  # Explicitly return a string
        user = await db.users.find_one({
            "email": login_data.email,
            "company_domain": login_data.company_domain
        })
        
        if not user:
            logger.warning(f"User does not exist: {login_data.email}")
            raise HTTPException(status_code=401, detail="User does not exist")
        
        if not verify_password(login_data.password, user["password_hash"]):
            logger.warning(f"Password verification failed: Input password length={len(login_data.password)}")
            logger.debug(f"Database hash value={user['password_hash']}")
            # Log the hash values during login and registration for comparison
            login_hash = get_password_hash(login_data.password)
            logger.debug(f"Login hash value={login_hash}")
            logger.debug(f"Registration hash value={user['password_hash']}")
            raise HTTPException(status_code=401, detail="Incorrect password")
        
        # Token generation logic
        token = create_access_token({"email": user["email"], "name": user["username"], "company_domain": user["company_domain"]})
        return token  # Directly return the string

    def _parse_duplicate_error(self, e: DuplicateKeyError) -> str:
        """Parse the specific field causing the unique key conflict"""
        details = e.details.get("keyPattern", {})
        if "email" in details:
            return "Email"
        elif "username" in details:
            return "Username"
        return "Field"
    
    async def get_users_by_domain(
        self,
        db: AsyncIOMotorDatabase,
        company_domain: str
    ) -> List[UserRecord]:
        """
        获取指定 company_domain 下的所有用户的 username 和 email
        """
        try:
            logger.debug(f"[AuthService] Fetching users for domain: {company_domain}")
            
            # 查询数据库，获取指定域名的用户
            users_cursor = db.users.find(
                {"company_domain": company_domain},
                {"_id": 1, "username": 1, "email": 1, "company_domain": 1}  # 包含 _id 字段
            )
            users = await users_cursor.to_list(length=None)
            
            # 将 _id 转换为字符串并重命名为 id
            for user in users:
                user["id"] = str(user.pop("_id"))  # 转换 _id 为字符串并重命名为 id
            
            logger.info(f"[AuthService] Retrieved {len(users)} users for domain: {company_domain}")
            return [UserRecord(**user) for user in users]  # 转换为 Pydantic 模型
        except Exception as e:
            logger.error(f"[AuthService] Failed to fetch users: {traceback.format_exc()}")
            raise HTTPException(
                status_code=500,
                detail="Failed to fetch users"
            )