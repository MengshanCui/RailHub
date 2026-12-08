from fastapi import Request, HTTPException, status
from app.mongodb_models.mongodb import mongodb
from app.core.config import settings
import logging
import re

logger = logging.getLogger("middleware")

async def tenant_middleware(request: Request, call_next):
    # 跳过静态路由
    if request.url.path.startswith(("/docs", "/openapi.json", "/health")):
        return await call_next(request)
    
    try:
        # ======================
        # 1. 智能路径分段解析
        # ======================
        path_segments = [p for p in request.url.path.split('/') if p]
        logger.debug(f"🛣 原始路径分段: {path_segments}")

        # 排除干扰路径段（根据常见路由结构）
        exclusion_list = ["api", "auth", "v1", "register", "login"]
        filtered_segments = [seg for seg in path_segments if seg not in exclusion_list]

        logger.debug(f"🔍 过滤后路径段: {filtered_segments}")

        # ======================
        # 2. 域名候选识别
        # ======================
        candidate = None
        for seg in filtered_segments:
            # 消毒处理：转换为小写并去除特殊字符
            clean_seg = seg.strip().lower()
            if re.fullmatch(settings.DOMAIN_REGEX, clean_seg):
                candidate = clean_seg
                break

        logger.debug(f"🏷 候选域名: {candidate}")

        # ======================
        # 3. 最终验证
        # ======================
        if not candidate:
            raise ValueError("无法从路径中提取有效域名")

        request.state.company_domain = candidate
        logger.info(f"✅ 域名验证通过: {candidate}")

        # 动态创建数据库连接
        async with mongodb.get_db(candidate) as db:
            request.state.db = db

            response = await call_next(request)
            return response

    except ValueError as e:
        logger.error(f"🚨 验证失败 | 路径: {request.url.path} | 错误: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_DOMAIN",
                "message": f"域名验证失败：{str(e)}",
                "expected_format": settings.DOMAIN_REGEX,
                "input_path": request.url.path
            }
        )
    