import secrets
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, UploadFile

from ai_service.core.config import get_settings
from ai_service.core.exceptions import AppError
from ai_service.parsers import DocumentParserService
from ai_service.schemas.document import ParsedDocument
from ai_service.schemas.response import ApiResponse

# 挂载在 main.py 的 /internal/v1 下，完整路径为 POST /internal/v1/documents/parse
router = APIRouter(prefix="/documents", tags=["documents"])


@lru_cache
def get_parser_service() -> DocumentParserService:
    """进程级复用单例解析服务，避免每次请求重建 RapidOcrEngine 导致重复加载 ONNX 会话。"""
    settings = get_settings()
    return DocumentParserService(
        max_file_size_bytes=settings.max_file_size_bytes,
        scanned_char_threshold=settings.scanned_char_threshold,
        docx_chars_per_page=settings.docx_chars_per_page,
        pdf_render_dpi=settings.pdf_render_dpi,
    )


def verify_internal_token(
    x_internal_token: Annotated[str | None, Header(alias="X-Internal-Token")] = None,
) -> None:
    """可选的内部调用鉴权：未配置 AI_INTERNAL_TOKEN 时直接放行，配置后用常量时间比对校验。"""
    expected = get_settings().internal_token
    if expected and not secrets.compare_digest(x_internal_token or "", expected):
        raise AppError(
            code="UNAUTHORIZED",
            message="Invalid or missing internal authentication token.",
            status_code=401,
        )


@router.post(
    "/parse",
    response_model=ApiResponse[ParsedDocument],
    dependencies=[Depends(verify_internal_token)],
)
def parse_document(
    file: Annotated[UploadFile, File()],
    document_id: Annotated[int, Form()],
    parser_service: Annotated[DocumentParserService, Depends(get_parser_service)],
    file_name: Annotated[str | None, Form()] = None,
) -> ApiResponse[ParsedDocument]:
    """解析 Java 传入的 .docx / 文本 PDF / 扫描 PDF 文件流（同步 def 由线程池执行防阻塞）。"""
    resolved_name = (file_name or file.filename or "").strip()

    # 有界读取（上限 + 1 字节）：防止恶意超大文件先打爆内存，交由下方大小校验返回 400
    content = file.file.read(parser_service.max_file_size_bytes + 1)
    parsed = parser_service.parse(content, document_id=document_id, file_name=resolved_name)
    return ApiResponse(data=parsed)
