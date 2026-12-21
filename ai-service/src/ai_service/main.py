from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ai_service.api.router import internal_router
from ai_service.core.config import get_settings
from ai_service.core.exceptions import AppError
from ai_service.schemas.response import ApiErrorResponse, ErrorDetail


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url=None,
    )

    # 类似 Spring Boot 的 GlobalExceptionHandler：统一将业务异常转换为 SPEC.md 错误信封
    # 与 response.py 分工不重复：response.py 只是返回体结构类（DTO），
    # 这里是运行时异常拦截器，负责把异常信息实际装配进 ApiErrorResponse 并带上 HTTP 状态码返回
    @application.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        payload = ApiErrorResponse(
            error=ErrorDetail(
                code=exc.code,
                message=exc.message,
                details=exc.details,
            )
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    # 统一接管 FastAPI 参数绑定/缺失错误（默认 422），转换为 400 VALIDATION_ERROR
    @application.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        payload = ApiErrorResponse(
            error=ErrorDetail(
                code="VALIDATION_ERROR",
                message="Request validation failed.",
                details={"errors": jsonable_encoder(exc.errors())},
            )
        )
        return JSONResponse(status_code=400, content=payload.model_dump())

    application.include_router(internal_router, prefix="/internal/v1")
    return application


app = create_app()

