from pathlib import Path

from ai_service.core.exceptions import ValidationError
from ai_service.parsers.docx_parser import DocxParser
from ai_service.parsers.ocr import OcrEngine, RapidOcrEngine
from ai_service.parsers.pdf_parser import PdfParser
from ai_service.schemas.document import ParsedDocument

# 对齐 SPEC.md 红线：单文件上限 30MB，仅允许 .pdf 与 .docx
DEFAULT_MAX_FILE_SIZE_BYTES = 30 * 1024 * 1024
SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx"})


class DocumentParserService:
    """文档解析统一门面：先完成安全边界校验，再按后缀分发到 PDF 或 DOCX 解析器。"""

    # 单独的 * 是 Python 的强制关键字参数分隔符：
    # 表示它后面的 max_file_size_bytes、scanned_char_threshold 等几个 int 参数必须写明参数名传入，
    # 防止以后按位置传参时把字数阈值和文件大小上限写串。

    # scanned_char_threshold: int = 20（扫描页判定字数阈值）
    # docx_chars_per_page: int = 1800（.docx 无显式分页符时的每页估算字数）
    # .docx 本质是流式 XML，不像 PDF 那样固定存每页排版边界；无显式分页符时，
    # docx_parser.py 按该字数上限将段落/表格分桶生成连续 page_no，与 PDF 引用结构统一。
    # pdf_render_dpi: int = 200（扫描 PDF 栅格化渲染分辨率）
    def __init__(
        self,
        ocr_engine: OcrEngine | None = None,
        *,
        max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
        scanned_char_threshold: int = 20,
        docx_chars_per_page: int = 1800,
        pdf_render_dpi: int = 200,
    ) -> None:
        self.max_file_size_bytes = max_file_size_bytes

        # 未注入外部 OCR 引擎时默认使用懒加载的 RapidOcrEngine
        engine = ocr_engine if ocr_engine is not None else RapidOcrEngine()

        self._pdf_parser = PdfParser(
            ocr_engine=engine,
            scanned_char_threshold=scanned_char_threshold,
            render_dpi=pdf_render_dpi,
        )
        self._docx_parser = DocxParser(chars_per_page=docx_chars_per_page)

    def parse(self, content: bytes, *, document_id: int, file_name: str) -> ParsedDocument:
        """校验文件名与字节大小，并分发给 _pdf_parser 或 _docx_parser，
        最终解析为标准 ParsedDocument。
        """
        cleaned_name = file_name.strip()
        extension = self._validate_file_name(cleaned_name)
        self._validate_content_size(content, cleaned_name)

        if extension == ".pdf":
            return self._pdf_parser.parse(content, document_id=document_id, file_name=cleaned_name)
        return self._docx_parser.parse(content, document_id=document_id, file_name=cleaned_name)

    # 校验文件名称和扩展名
    @staticmethod
    def _validate_file_name(file_name: str) -> str:
        # Path(".pdf").suffix 为空串，可自动拦截无主名的畸形文件名；后缀统一转小写兼容 .PDF/.DOCX
        path = Path(file_name)
        suffix = path.suffix.lower()
        if not file_name or not path.stem or suffix not in SUPPORTED_EXTENSIONS:
            raise ValidationError(
                "Only .pdf and .docx files are supported.",
                details={"file_name": file_name},
            )
        return suffix

    def _validate_content_size(self, content: bytes, file_name: str) -> None:
        # 拦截 0 字节空文件与超过 30MB 上限的大文件，防止内存放大攻击
        file_size = len(content)
        if file_size == 0:
            raise ValidationError(
                "Uploaded file must not be empty.",
                details={"file_name": file_name},
            )
        if file_size > self.max_file_size_bytes:
            raise ValidationError(
                f"Uploaded file exceeds maximum size of {self.max_file_size_bytes} bytes.",
                details={
                    "file_name": file_name,
                    "file_size": file_size,
                    "max_file_size_bytes": self.max_file_size_bytes,
                },
            )
