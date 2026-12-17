from fastapi import FastAPI

from ai_service.api.router import internal_router
from ai_service.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url=None,
    )
    application.include_router(internal_router, prefix="/internal/v1")
    return application


app = create_app()

