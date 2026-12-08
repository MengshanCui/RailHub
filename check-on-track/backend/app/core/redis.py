import logging
from redis import Redis, ConnectionPool, RedisError
from redis.retry import Retry
from redis.backoff import ExponentialBackoff
from app.core.config import settings

logger = logging.getLogger("redis")

class RedisClient:
    """Redis 连接管理类"""
    
    _instance = None
    
    def __new__(cls):
        if not cls._instance:
            cls._instance = super().__new__(cls)
            cls._instance.init_connection()
        return cls._instance
    
    def init_connection(self):
        """初始化连接池"""
        try:
            self.pool = ConnectionPool(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                password=settings.REDIS_PASSWORD,
                db=settings.REDIS_DB,
                decode_responses=True,  # 自动解码为字符串
                max_connections=20,      # 最大连接数
                retry_on_timeout=True,
                retry=Retry(ExponentialBackoff(), 3)  # 指数退避重试
            )
            logger.info("Redis 连接池初始化成功")
        except RedisError as e:
            logger.error(f"Redis 连接失败: {str(e)}")
            raise

    @property
    def client(self) -> Redis:
        """获取 Redis 客户端实例"""
        return Redis(connection_pool=self.pool)

# 全局 Redis 客户端实例
redis_client = RedisClient().client

def ping_redis():
    """健康检查：测试 Redis 连接"""
    try:
        return redis_client.ping()
    except RedisError as e:
        logger.error(f"Redis 健康检查失败: {str(e)}")
        return False