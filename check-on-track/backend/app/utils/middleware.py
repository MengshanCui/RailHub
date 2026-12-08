from fastapi import Request, HTTPException, WebSocket, status
from fastapi.responses import JSONResponse
from app.mongodb_models.mongodb import mongodb
from app.core.config import settings
import logging
import re

logger = logging.getLogger("middleware")

async def tenant_middleware(request: Request, call_next):
    # Skip static routes and WebSocket handshake requests (handled separately)
    if request.url.path.startswith(("/docs", "/openapi.json", "/health")) or \
       "websocket" in request.headers.get("connection", "").lower():
        return await call_next(request)
    
    try:
        path_segments = [p for p in request.url.path.split('/') if p]
        logger.debug(f"🛣 Original path segments: {path_segments}")

        # Extend exclusion list (add WebSocket-related paths)
        exclusion_list = ["api", "auth", "v1", "register", "login", "chat", "ws", "stopGeneration", "users"]
        filtered_segments = [seg for seg in path_segments if seg not in exclusion_list]

        logger.debug(f"🔍 Filtered path segments: {filtered_segments}")

        candidate = None
        for seg in filtered_segments:
            clean_seg = seg.strip().lower()
            if re.fullmatch(settings.DOMAIN_REGEX, clean_seg):
                candidate = clean_seg
                break

        if not candidate:
            raise ValueError("Unable to extract a valid domain from the path")

        request.state.company_domain = candidate
        logger.info(f"✅ Domain validation passed: {candidate}")

        # Use asynchronous context manager to manage database connection
        async with mongodb.get_db(candidate) as db:
            request.state.db = db
            logger.debug(f"request content: {request}")
            response = await call_next(request)
            return response

    except ValueError as e:
        logger.error(f"🚨 Validation failed | Path: {request.url.path} | Error: {str(e)}")
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "code": "INVALID_DOMAIN",
                "message": f"Domain validation failed: {str(e)}",
                "expected_format": settings.DOMAIN_REGEX,
                "input_path": request.url.path
            }
        )

async def websocket_tenant_middleware(websocket: WebSocket, call_next):
    """ Middleware specifically for handling WebSocket connections """
    try:
        path_segments = [p for p in websocket.url.path.split('/') if p]
        logger.debug(f"🛣 [WS] Original path segments: {path_segments}")

        exclusion_list = ["api", "auth", "v1", "chat", "ws", "stopGeneration", "completions", "railsRutgers", "railChat"]
        filtered_segments = [seg for seg in path_segments if seg not in exclusion_list]

        logger.debug(f"🔍 [WS] Filtered path segments: {filtered_segments}")

        candidate = None
        for seg in filtered_segments:
            clean_seg = seg.strip().lower()
            if re.fullmatch(settings.DOMAIN_REGEX, clean_seg):
                candidate = clean_seg
                break

        if not candidate:
            raise ValueError("WebSocket connection lacks a valid domain")

        websocket.state.company_domain = candidate
        logger.info(f"✅ [WS] Domain validation passed: {candidate}")

        # Use asynchronous context manager to manage database connection
        async with mongodb.get_db(candidate) as db:
            websocket.state.db = db
            return await call_next(websocket)

    except ValueError as e:
        logger.error(f"🚨 [WS] Validation failed | Path: {websocket.url.path} | Error: {str(e)}")
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)