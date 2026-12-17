from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from ai_service.core.config import get_settings
from ai_service.schemas.response import ApiResponse

router = APIRouter(tags=["system"])


class HealthData(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    version: str
    environment: str


@router.get("/health", response_model=ApiResponse[HealthData])
def health_check() -> ApiResponse[HealthData]:
    settings = get_settings()
    return ApiResponse(
        data=HealthData(
            service=settings.app_name,
            version=settings.app_version,
            environment=settings.environment,
        )
    )

