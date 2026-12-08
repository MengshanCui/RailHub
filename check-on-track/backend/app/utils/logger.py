# app/utils/logger.py

import logging
import sys
from pathlib import Path
from logging.handlers import RotatingFileHandler
from app.core.config import settings

# 确保日志目录存在
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

# 创建基础日志记录器
logger = logging.getLogger("app")
logger.setLevel(logging.DEBUG)

# 日志格式
formatter = logging.Formatter(
    "%(asctime)s - %(name)s - %(levelname)s - %(message)s [%(filename)s:%(lineno)d]"
)

# 控制台处理器
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setFormatter(formatter)
console_handler.setLevel(logging.INFO)

# 文件处理器（自动轮转）
file_handler = RotatingFileHandler(
    filename=LOG_DIR / "app.log",
    maxBytes=10 * 1024 * 1024,  # 10MB
    backupCount=5,
    encoding="utf-8"
)
file_handler.setFormatter(formatter)
file_handler.setLevel(logging.DEBUG)

# 根据环境配置处理器
if settings.ENV == "production":
    logger.addHandler(file_handler)
else:
    logger.addHandler(console_handler)
    logger.addHandler(file_handler)

# 禁止传播到根日志记录器
logger.propagate = False