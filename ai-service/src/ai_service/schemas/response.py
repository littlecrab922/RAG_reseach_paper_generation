from typing import Any

from pydantic import BaseModel


class ApiResponse[DataT](BaseModel):
    """统一成功响应信封：{"success": true, "data": ...}。"""

    success: bool = True
    data: DataT


class ErrorDetail(BaseModel):
    """标准错误明细，对齐 SPEC.md §1.1 / §1.3 错误码规范。"""

    code: str
    message: str
    details: dict[str, Any] | None = None


class ApiErrorResponse(BaseModel):
    """统一失败响应信封：{"success": false, "error": {...}}。"""

    success: bool = False
    error: ErrorDetail

