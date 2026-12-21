import pymupdf

from ai_service.core.exceptions import ValidationError
from ai_service.parsers.ocr import OcrEngine, OcrLine
from ai_service.schemas.document import ParsedBlock, ParsedDocument, ParsedPage


class PdfParser:
    """PDF 解析器：文本页直接走 PyMuPDF 提取，扫描页按页自动回退至轻量 OCR。"""

    def __init__(
        self,
        *,
        ocr_engine: OcrEngine,
        scanned_char_threshold: int = 20,
        render_dpi: int = 200,
    ) -> None:
        self.ocr_engine = ocr_engine
        # 单页原生非空白字符数低于该阈值且含图时，判定为扫描页（兼容带水印/页眉的扫描件）
        self.scanned_char_threshold = max(0, scanned_char_threshold)
        # 扫描页栅格化清晰度：200 DPI 兼顾中文金融数字识别率与 CPU 推理耗时
        self.render_dpi = max(72, render_dpi)

    def parse(self, content: bytes, *, document_id: int, file_name: str) -> ParsedDocument:
        try:
            # 从内存字节流打开 PDF，不落磁盘
            pdf = pymupdf.open(stream=content, filetype="pdf")
        except (pymupdf.FileDataError, RuntimeError, ValueError, OSError) as exc:
            # 损坏或伪造 PDF 统一转为 HTTP 400 校验异常，避免底层异常穿透成 500
            raise ValidationError(
                "Invalid or corrupted PDF file.",
                details={"file_name": file_name},
            ) from exc

        with pdf:
            # 尝试空密码兼容仅限制编辑的 PDF；真正带打开口令的加密文档明确拒绝
            if pdf.is_encrypted and not pdf.authenticate(""):
                raise ValidationError(
                    "Encrypted PDF files are not supported.",
                    details={"file_name": file_name},
                )
            if len(pdf) == 0:
                raise ValidationError(
                    "PDF file contains no pages.",
                    details={"file_name": file_name},
                )

            pages: list[ParsedPage] = []
            is_scanned = False
            # PDF 逻辑坐标系固定为 72 DPI，将 OCR 像素坐标乘以 72/render_dpi 映射回 PDF 点位
            coord_scale = 72.0 / self.render_dpi

            for page_no, page in enumerate(pdf, start=1):
                native_blocks, native_non_ws_chars = self._extract_native_blocks(page)
                has_images = bool(page.get_images(full=True))

                # 逐页分流：原生文本稀疏且存在嵌入式图片 -> 判定扫描页走 OCR；
                # 既无文字也无图片的纯空白页直接跳过 OCR，避免无谓消耗和误标 is_scanned
                if native_non_ws_chars < self.scanned_char_threshold and has_images:
                    is_scanned = True
                    # 发现扫描页后，用 PyMuPDF 把那一页转成 PNG，后续交给 `RapidOCR` 识字
                    pixmap = page.get_pixmap(dpi=self.render_dpi, alpha=False)
                    ocr_lines = self.ocr_engine.extract(pixmap.tobytes("png"))
                    ocr_blocks = self._build_ocr_blocks(ocr_lines, coord_scale)
                    # 若整页图片未识出文字但原本有少量页眉/标注，回退保留原生块不丢信息
                    blocks = ocr_blocks if ocr_blocks else native_blocks
                else:
                    blocks = native_blocks

                page_text = "\n".join(block.text for block in blocks)
                pages.append(ParsedPage(page_no=page_no, text=page_text, blocks=blocks))

        char_count = sum(len(page.text) for page in pages)
        return ParsedDocument(
            document_id=document_id,
            page_count=len(pages),
            char_count=char_count,
            is_scanned=is_scanned,
            pages=pages,
        )

    @staticmethod
    def _extract_native_blocks(page: pymupdf.Page) -> tuple[list[ParsedBlock], int]:
        """提取 PDF 页面原生文本块，按阅读顺序（sort=True）排列并统计非空白字数。"""
        raw_blocks = page.get_text("blocks", sort=True)
        blocks: list[ParsedBlock] = []
        non_ws_chars = 0

        for item in raw_blocks:
            x0, y0, x1, y1, raw_text, _block_no, block_type = item
            # block_type == 0 表示文本块，1 表示图片块（跳过图片占位块）
            if block_type != 0:
                continue
            cleaned = str(raw_text).replace("\r\n", "\n").strip()
            if not cleaned:
                continue
            non_ws_chars += len("".join(cleaned.split()))
            blocks.append(
                ParsedBlock(
                    block_index=len(blocks),
                    text=cleaned,
                    bbox=[
                        round(float(x0), 2),
                        round(float(y0), 2),
                        round(float(x1), 2),
                        round(float(y1), 2),
                    ],
                )
            )

        return blocks, non_ws_chars

    @staticmethod
    def _build_ocr_blocks(ocr_lines: list[OcrLine], coord_scale: float) -> list[ParsedBlock]:
        """将 OCR 输出行转为 ParsedBlock，并把像素坐标缩放回 PDF 72-DPI 坐标系。"""
        blocks: list[ParsedBlock] = []
        for line in ocr_lines:
            cleaned = line.text.strip()
            if not cleaned:
                continue
            x0, y0, x1, y1 = line.bbox
            blocks.append(
                ParsedBlock(
                    block_index=len(blocks),
                    text=cleaned,
                    bbox=[
                        round(float(x0) * coord_scale, 2),
                        round(float(y0) * coord_scale, 2),
                        round(float(x1) * coord_scale, 2),
                        round(float(y1) * coord_scale, 2),
                    ],
                )
            )
        return blocks
