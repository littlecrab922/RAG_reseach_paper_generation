from typing import Any


class AppError(Exception):
    """统一业务异常基类，用于全局异常处理器转换为 SPEC.md 规定的错误信封。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        # 机器可读的稳定错误码（如 VALIDATION_ERROR），供 Java 端做精确判断
        self.code = code
        # 人类可读的错误摘要
        self.message = message
        # 对应的 HTTP 状态码
        self.status_code = status_code
        # 可选的上下文明细（如触发失败的文件名、超限字节数等）
        self.details = details


class ValidationError(AppError):
    """入参或上传文件校验失败异常（统一映射为 HTTP 400 + VALIDATION_ERROR）。"""

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            code="VALIDATION_ERROR",
            message=message,
            status_code=400,
            details=details,
        )
