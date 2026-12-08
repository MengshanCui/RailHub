import os
from datetime import datetime
from uuid import uuid4
from pathlib import Path
from fastapi import APIRouter, Depends, File, UploadFile, status, HTTPException, Request
from fastapi import Path as FastAPIPath  # Alias FastAPI's Path
from motor.motor_asyncio import AsyncIOMotorDatabase
from motor.motor_asyncio import AsyncIOMotorGridFSBucket
import aiofiles  # For asynchronous file handling
from sqlalchemy.orm import Session
from app.core.config import settings  # For configuration settings
from app.models.KnowledgeFile import KnowledgeFile  # SQLAlchemy model for file metadata
from app.mongodb_models.userService import UserService  # For user authentication
from app.mongodb_models.mongodb import MongoDB  # For MongoDB connection
from app.utils.dependencies import get_auth_service, get_tenant_db
import logging
logger = logging.getLogger("fileRouter")

router = APIRouter(
    prefix="/{company_domain}/files",    # Optional: Route prefix
    tags=["File Management"]            # Optional: Swagger documentation tag
)

# Configuration for file storage
UPLOAD_DIR = Path("uploads")  # Local storage directory
ALLOWED_EXTENSIONS = {"pdf", "docx", "txt", "md"}  # Allowed file types
MAX_FILE_SIZE = 100 * 1024 * 1024  # 100MB

class StorageService:
    """Abstract class for storage services (supports extending to different storage backends)."""
    async def save_file(self, file: UploadFile) -> dict:
        raise NotImplementedError

class LocalStorageService(StorageService):
    """Local file system storage with company-specific directories."""
    def __init__(self, upload_dir: Path = UPLOAD_DIR):
        self.upload_dir = upload_dir
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    async def save_file(self, file: UploadFile, company_domain: str) -> dict:
        # Create a directory for the company
        company_dir = self.upload_dir / company_domain
        company_dir.mkdir(parents=True, exist_ok=True)

        # Generate a unique file name
        file_ext = Path(file.filename).suffix
        secure_name = file.filename.replace("..", "").strip()  # Prevent path traversal
        file_path = company_dir / secure_name

        # Check if a file with the same name already exists
        if file_path.exists():
            raise HTTPException(
                status_code=400,
                detail=f"A file with the name '{file.filename}' already exists in the company directory."
            )

        # Save the file to the company-specific directory
        async with aiofiles.open(file_path, "wb") as buffer:
            while content := await file.read(1024 * 1024):  # Read in 1MB chunks
                await buffer.write(content)

        return {
            "stored_filename": secure_name,
            "file_path": str(file_path.absolute()),
            "content_type": file.content_type
        }

class GridFSStorageService(StorageService):
    """MongoDB GridFS storage."""
    def __init__(self, db: AsyncIOMotorDatabase):
        self.fs = AsyncIOMotorGridFSBucket(db)

    async def save_file(self, file: UploadFile) -> dict:
        file_id = await self.fs.upload_from_stream(
            filename=file.filename,
            source=file.file,
            metadata={
                "content_type": file.content_type,
                "original_filename": file.filename
            }
        )
        return {
            "stored_filename": str(file_id),
            "file_path": f"gridfs://{file_id}",
            "content_type": file.content_type
        }

# Choose the storage method based on configuration (example uses local storage)
storage_service = LocalStorageService()

from fastapi import Header

@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_file(
    request: Request,
    file: UploadFile = File(..., description="Upload a file (maximum size: 100MB)"),
    company_domain: str = FastAPIPath(..., regex=settings.DOMAIN_REGEX),
    authorization: str = Header(None),
    db: AsyncIOMotorDatabase = Depends(get_tenant_db),
):
    logger.info(f"[Upload File] Endpoint hit for company_domain: {company_domain}")
    
    # ----------------------------
    # 1. Extract and validate the token
    # ----------------------------
    if not authorization or not authorization.startswith("Bearer "):
        logger.warning("[Upload File] Missing or invalid Authorization header")
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid Authorization header"
        )
    
    token = authorization.split(" ")[1]  # Extract the token
    logger.debug(f"[Upload File] Extracted token: {token}")
    
    try:
        current_user = await UserService.get_current_user(token)  # Await the coroutine
        logger.info(f"[Upload File] Token validated. Current user: {current_user}")
    except Exception as e:
        logger.error(f"[Upload File] Token validation failed: {e}")
        raise HTTPException(
            status_code=401,
            detail="Token validation failed"
        )

    # ----------------------------
    # 2. Validate file type and size
    # ----------------------------
    file_ext = Path(file.filename).suffix[1:].lower()
    logger.debug(f"[Upload File] File extension: {file_ext}")
    if file_ext not in ALLOWED_EXTENSIONS:
        logger.warning(f"[Upload File] Unsupported file type: {file_ext}")
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type. Allowed types: {', '.join(ALLOWED_EXTENSIONS)}"
        )

    file.file.seek(0, os.SEEK_END)
    file_size = file.file.tell()
    logger.debug(f"[Upload File] File size: {file_size} bytes")
    if file_size > MAX_FILE_SIZE:
        logger.warning(f"[Upload File] File size exceeds limit: {file_size} bytes")
        raise HTTPException(
            status_code=413,
            detail=f"File size exceeds the limit (maximum {MAX_FILE_SIZE//1024//1024}MB)"
        )
    file.file.seek(0)

    # ----------------------------
    # 3. Save the file
    # ----------------------------
    try:
        logger.info(f"[Upload File] Saving file: {file.filename}")
        storage_result = await storage_service.save_file(file, company_domain)
        logger.info(f"[Upload File] File saved successfully: {storage_result}")
    except Exception as e:
        logger.error(f"[Upload File] File saving failed: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"File saving failed: {str(e)}"
        )

    # ----------------------------
    # 4. Save metadata to MongoDB
    # ----------------------------
    file_metadata = {
        "original_filename": file.filename,
        **storage_result,
        "uploader_id": current_user["id"],  # Access the user ID
        "company_id": company_domain,
        "upload_time": datetime.utcnow(),
        "file_size": file_size
    }
    logger.debug(f"[Upload File] File metadata: {file_metadata}")

    try:
        result = await db.knowledge_files.insert_one(file_metadata)
        logger.info(f"[Upload File] Metadata saved to MongoDB with ID: {result.inserted_id}")
    except Exception as e:
        logger.error(f"[Upload File] Metadata saving failed: {e}")
        # Rollback: Delete the stored file if metadata saving fails
        if isinstance(storage_service, LocalStorageService):
            (UPLOAD_DIR / storage_result["stored_filename"]).unlink(missing_ok=True)
            logger.warning(f"[Upload File] Rolled back file storage: {storage_result['stored_filename']}")
        raise HTTPException(
            status_code=500,
            detail=f"Metadata saving failed: {str(e)}"
        )

    # ----------------------------
    # 5. Return a standardized response
    # ----------------------------
    response = {
        "id": str(result.inserted_id),
        "original_name": file.filename,
        "stored_name": storage_result["stored_filename"],
        "download_url": f"/files/{result.inserted_id}",
        "size": file_size
    }
    logger.info(f"[Upload File] Upload successful. Response: {response}")
    return response

@router.get("/", status_code=status.HTTP_200_OK)
async def list_files(
    company_domain: str = FastAPIPath(..., regex=settings.DOMAIN_REGEX),
    db: AsyncIOMotorDatabase = Depends(get_tenant_db),
):
    """
    List all files for the given company domain.
    """
    logger.info(f"[List Files] Endpoint hit for company_domain: {company_domain}")
    try:
        # Query the database for files belonging to the company domain
        files = await db.knowledge_files.find({"company_id": company_domain}).to_list(length=100)
        if not files:
            logger.info(f"[List Files] No files found for company_domain: {company_domain}")
            return {"message": "No files found for this company domain."}

        # Log the IDs of the retrieved files
        file_ids = [str(file["_id"]) for file in files]
        logger.info(f"[List Files] Retrieved file IDs: {file_ids}")

        # Format the response
        response = [
            {
                "id": str(file["_id"]),
                "original_name": file["original_filename"],
                "stored_name": file["stored_filename"],
                "upload_time": file["upload_time"],
                "size": file["file_size"],
                "content_type": file["content_type"],
                "download_url": f"/{company_domain}/files/{file['_id']}",
            }
            for file in files
        ]
        logger.info(f"[List Files] Retrieved {len(response)} files for company_domain: {company_domain}")
        return response
    except Exception as e:
        logger.error(f"[List Files] Error retrieving files for company_domain {company_domain}: {e}")
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve files."
        )

from bson import ObjectId  # Import ObjectId for MongoDB queries

@router.delete("/{file_id}", status_code=status.HTTP_200_OK)
async def delete_file(
    company_domain: str = FastAPIPath(..., regex=settings.DOMAIN_REGEX),
    file_id: str = FastAPIPath(..., description="The ID of the file to delete"),
    db: AsyncIOMotorDatabase = Depends(get_tenant_db),
):
    """
    Delete a file by its ID, including its physical file in the uploads folder.
    """
    logger.info(f"[Delete File] Endpoint hit for company_domain: {company_domain}, file_id: {file_id}")

    try:
        # Convert file_id to ObjectId
        try:
            file_object_id = ObjectId(file_id)
        except Exception:
            logger.warning(f"[Delete File] Invalid file_id: {file_id}")
            raise HTTPException(
                status_code=400,
                detail="Invalid file ID format"
            )

        # Find the file metadata in the database
        file_metadata = await db.knowledge_files.find_one({"_id": file_object_id, "company_id": company_domain})
        if not file_metadata:
            logger.warning(f"[Delete File] File not found: {file_id}")
            raise HTTPException(
                status_code=404,
                detail="File not found"
            )

        # Delete the file from the uploads folder
        file_path = Path(file_metadata["file_path"])  # Ensure file_path is stored in the database
        if file_path.exists():
            file_path.unlink()  # Physically delete the file
            logger.info(f"[Delete File] File deleted from uploads folder: {file_path}")
            
        else:
            logger.warning(f"[Delete File] File not found in uploads folder: {file_path}")

        # Delete the file metadata from the database
        delete_result = await db.knowledge_files.delete_one({"_id": file_object_id})
        if delete_result.deleted_count == 0:
            logger.warning(f"[Delete File] Failed to delete metadata for file_id: {file_id}")
            raise HTTPException(
                status_code=500,
                detail="Failed to delete file metadata"
            )

        logger.info(f"[Delete File] File deleted successfully: {file_id}")
        return {"message": "File deleted successfully"}

    except Exception as e:
        logger.error(f"[Delete File] Error deleting file {file_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail="Failed to delete file"
        )

from fastapi import Body

@router.put("/chat-settings", status_code=status.HTTP_200_OK)
async def upsert_chat_settings(
    company_domain: str = FastAPIPath(..., regex=settings.DOMAIN_REGEX),
    settings_data: dict = Body(..., description="Chat settings data"),
    db: AsyncIOMotorDatabase = Depends(get_tenant_db),
):
    """
    Create or update chat settings for a company domain.
    """
    logger.info(f"[Upsert Chat Settings] Endpoint hit for company_domain: {company_domain}")

    try:
        # Check if settings already exist for the company domain
        existing_settings = await db.chat_settings.find_one({"companyContext": company_domain})

        if existing_settings:
            # Update existing settings
            update_result = await db.chat_settings.update_one(
                {"companyContext": company_domain},
                {"$set": settings_data}
            )
            logger.info(f"[Upsert Chat Settings] Updated settings for company_domain: {company_domain}")
        else:
            # Insert new settings
            settings_data["companyContext"] = company_domain
            insert_result = await db.chat_settings.insert_one(settings_data)
            logger.info(f"[Upsert Chat Settings] Created new settings for company_domain: {company_domain}")

        return {"message": "Chat settings saved successfully"}
    except Exception as e:
        logger.error(f"[Upsert Chat Settings] Error saving settings for company_domain {company_domain}: {e}")
        raise HTTPException(
            status_code=500,
            detail="Failed to save chat settings"
        )

@router.get("/chat-settings", status_code=status.HTTP_200_OK)
async def get_chat_settings(
    company_domain: str = FastAPIPath(..., regex=settings.DOMAIN_REGEX),
    db: AsyncIOMotorDatabase = Depends(get_tenant_db),
):
    """
    Retrieve chat settings for a company domain. Return an empty response if no settings exist.
    """
    logger.info(f"[Get Chat Settings] Endpoint hit for company_domain: {company_domain}")

    try:
        # Fetch settings from the database
        settings = await db.chat_settings.find_one({"companyContext": company_domain})
        if not settings:
            logger.info(f"[Get Chat Settings] No settings found for company_domain: {company_domain}")
            return {}

        # Remove MongoDB's internal `_id` field from the response
        settings.pop("_id", None)
        logger.info(f"[Get Chat Settings] Retrieved settings for company_domain: {company_domain}")
        return settings
    except Exception as e:
        logger.error(f"[Get Chat Settings] Error retrieving settings for company_domain {company_domain}: {e}")
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve chat settings"
        )