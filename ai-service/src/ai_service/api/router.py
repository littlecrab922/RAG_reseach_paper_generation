from fastapi import APIRouter

from ai_service.api.routes.documents import router as documents_router
from ai_service.api.routes.health import router as health_router

# 这里就是把方法的route通过fastapi给抛出来，提供给外部调用
internal_router = APIRouter()
internal_router.include_router(health_router)
internal_router.include_router(documents_router)

