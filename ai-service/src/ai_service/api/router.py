from fastapi import APIRouter

from ai_service.api.routes.health import router as health_router

internal_router = APIRouter()
internal_router.include_router(health_router)

