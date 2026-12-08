from pydantic_settings import BaseSettings  # Correct import for BaseSettings
from pydantic import Field
from typing import ClassVar

class Settings(BaseSettings):  # Use BaseSettings from pydantic-settings

    STORAGE_PATH: str = "./uploads"
    ALGORITHM: str = "HS256"
    STORAGE_BASE_PATH: str = "./uploads"
    ALLOWED_FILE_TYPES: list = ["pdf", "docx", "xlsx", "pptx", "txt"]
    MAX_FILE_SIZE_MB: int = 100  # 最大文件大小限制

    # 数据库配置
    DATABASE_URL: str = Field(..., env="DATABASE_URL")
    
    # 新增缺失的字段
    data_path: str = Field(default="./data/raw_docs", env="DATA_PATH")
    chroma_db_path: str = Field(default="./vector_db/chroma_data", env="CHROMA_DB_PATH")
    model_name: str = Field(default="Qwen/Qwen2.5-1.5B", env="MODEL_NAME")
    embed_model: str = Field(default="BAAI/bge-small-zh-v1.5", env="EMBED_MODEL")
    milvus_host: str = Field(default="localhost", env="MILVUS_HOST")
    milvus_port: int = Field(default=19530, env="MILVUS_PORT")

    # 其他必要配置
    SECRET_KEY: str = Field(min_length=32)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=1440, env="ACCESS_TOKEN_EXPIRE_MINUTES")

    MAX_LOGIN_ATTEMPTS: int = 5
    LOGIN_TIMEOUT_MINUTES: int = 15

    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""
    REDIS_DB: int = 0

    ENV: str = "development"

    FILE_CHUNK_SIZE: int = 1024 * 1024  # 1MB分块大小

    DOMAIN_REGEX: ClassVar[str] = r"^[A-Za-z0-9](?:[A-Za-z0-9-]{1,22}[A-Za-z0-9])?$"

    # MongoDB 连接信息
    MONGO_URI: str = "mongodb://127.0.0.1:27017"
    DATABASE_NAME: str = "ManagementDB"

    DOMAIN_MAIN: str = "saas.com"
    SUBDOMAIN_REGEX: str = r"^[a-z0-9-]{3,24}$"  # 示例：允许小写字母、数字、短横线，3-24字符
    DEV_SUBDOMAIN: str = "dev"
    SUBDOMAIN_RULES_DOC: str = "https://help.saas.com/subdomain-rules"
    
    # 跳过路径
    SKIP_PATHS: list = [
        "/docs", 
        "/openapi.json",
        "/health",
        "/favicon.ico"
    ]
    
    # 支持信息
    SUPPORT_EMAIL: str = "support@saas.com"

    class Config:
        env_file = ".env"  # 指定环境文件路径
        env_file_encoding = 'utf-8'

settings = Settings()
