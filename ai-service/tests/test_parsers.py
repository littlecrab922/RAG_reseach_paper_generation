import io

import docx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from ai_service.core.exceptions import ValidationError
from ai_service.main import app
from ai_service.parsers import DocumentParserService, OcrLine, RapidOcrEngine


class FakeOcrEngine:
    """Deterministic in-memory OCR double for unit tests."""

    def __init__(self, responses: list[list[OcrLine]] | None = None) -> None:
        self._responses = list(responses or [])
        self.call_count = 0
        self.received_images: list[bytes] = []

    def extract(self, image_bytes: bytes) -> list[OcrLine]:
        self.call_count += 1
        self.received_images.append(image_bytes)
        if self._responses:
            return self._responses.pop(0)
        return [
            OcrLine(
                text=f"OCR fallback page {self.call_count}",
                bbox=[40.0, 60.0, 420.0, 110.0],
            )
        ]

# 创建 .docx 测试文件（注意是新版 docx，旧版二进制 .doc 会被拒绝）
# 入参是 paragraphs（段落列表）、tables（表格列表）、page_breaks_after（在第几段后插分页符）
# 返回文件字节流
def _build_docx_bytes(
    paragraphs: list[str],
    tables: list[list[list[str]]] | None = None,
    page_breaks_after: set[int] | None = None,
) -> bytes:
    document = docx.Document()
    breaks = page_breaks_after or set()
    for idx, text in enumerate(paragraphs):
        document.add_paragraph(text)
        if idx in breaks:
            document.add_page_break()

    for table_rows in tables or []:
        if not table_rows:
            continue
        table = document.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for row_idx, row_values in enumerate(table_rows):
            for col_idx, cell_value in enumerate(row_values):
                table.cell(row_idx, col_idx).text = cell_value

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# 创建文字版 PDF 测试文件
# 入参 pages: list[list[str]] 是“页 × 行”的二维结构：
# 外层每个元素代表 1 页，内层每个元素代表该页中的每一行文字
# 返回文件字节流
def _build_text_pdf_bytes(pages: list[list[str]]) -> bytes:
    pdf = pymupdf.open()
    try:
        for lines in pages:
            page = pdf.new_page(width=595, height=842)
            for idx, line in enumerate(lines):
                page.insert_text((72, 90 + idx * 40), line, fontsize=12)
        return pdf.tobytes()
    finally:
        pdf.close()

# 渲染一张白底黑字的 PNG 图片（返回图片字节流）
# 用途：模拟扫描版 PDF（本质就是没有文本层、每页只贴了一张图片的 PDF），
# 供下面的 _build_scanned_pdf_bytes 和 _build_mixed_pdf_bytes 贴进 PDF 页面
def _render_text_png(text: str) -> bytes:
    image = Image.new("RGB", (960, 260), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=42)
    draw.text((40, 90), text, fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()

# 创建纯扫描版 PDF 测试文件（无原生文本层，每页只嵌图片）
# 入参 page_texts: list[str] 是每一页扫描图上要画的文字列表（几个字符串就生成几页）
# 返回文件字节流
def _build_scanned_pdf_bytes(page_texts: list[str]) -> bytes:
    pdf = pymupdf.open()
    try:
        for text in page_texts:
            page = pdf.new_page(width=595, height=842)
            png_bytes = _render_text_png(text)
            page.insert_image(pymupdf.Rect(36, 120, 559, 262), stream=png_bytes)
        return pdf.tobytes()
    finally:
        pdf.close()


# 创建混合 PDF（文字页 + 扫描图片页）测试文件，模拟“正文电子版 + 签字盖章扫描页”
# 入参 text_page_lines：第 1 页（原生电子文本页）的多行文字
# 入参 scanned_page_text：第 2 页（扫描图片页）画在图片上的文字
# 返回文件字节流
def _build_mixed_pdf_bytes(text_page_lines: list[str], scanned_page_text: str) -> bytes:
    pdf = pymupdf.open()
    try:
        page1 = pdf.new_page(width=595, height=842)
        for idx, line in enumerate(text_page_lines):
            page1.insert_text((72, 90 + idx * 40), line, fontsize=12)

        page2 = pdf.new_page(width=595, height=842)
        png_bytes = _render_text_png(scanned_page_text)
        page2.insert_image(pymupdf.Rect(36, 120, 559, 262), stream=png_bytes)
        return pdf.tobytes()
    finally:
        pdf.close()

# 验证 .docx 能同时提取正文段落与表格内容，并按显式分页符正确分页（bbox 为 None）
def test_parse_docx_extracts_paragraphs_tables_and_explicit_page_breaks() -> None:
    content = _build_docx_bytes(
        paragraphs=[
            "第一条 融资租赁合同编号 FL-2026-001",
            "第二条 租赁本金人民币壹佰贰拾万元整",
            "第三条 租赁期限自2026年01月01日至2028年12月31日",
        ],
        tables=[
            [
                ["出租人", "华融金融租赁股份有限公司"],
                ["承租人", "星辰精密制造有限公司"],
            ]
        ],
        page_breaks_after={1},
    )
    service = DocumentParserService(ocr_engine=FakeOcrEngine())

    parsed = service.parse(content, document_id=1001, file_name="lease_contract.DOCX")

    assert parsed.document_id == 1001
    assert parsed.is_scanned is False
    assert parsed.page_count == 2
    assert [page.page_no for page in parsed.pages] == [1, 2]
    assert "FL-2026-001" in parsed.pages[0].text
    assert "华融金融租赁股份有限公司" in parsed.pages[1].text
    assert "星辰精密制造有限公司" in parsed.pages[1].text
    assert parsed.char_count == sum(len(page.text) for page in parsed.pages)
    assert all(block.bbox is None for page in parsed.pages for block in page.blocks)
    assert [block.block_index for block in parsed.pages[0].blocks] == [0, 1]

# 验证 .docx 无显式分页符时，按字数阈值（docx_chars_per_page）自动估算切分多页
# （不是测标题；因为 Word 无固定排版页码，长文档需按字数估算 page_no）
def test_parse_docx_estimates_pages_by_char_threshold_without_explicit_breaks() -> None:
    content = _build_docx_bytes(
        paragraphs=[
            "第一段" + ("甲" * 60),
            "第二段" + ("乙" * 60),
            "第三段" + ("丙" * 60),
        ]
    )
    service = DocumentParserService(ocr_engine=FakeOcrEngine(), docx_chars_per_page=100)

    parsed = service.parse(content, document_id=1002, file_name="long_report.docx")

    assert parsed.is_scanned is False
    assert parsed.page_count >= 2
    assert [page.page_no for page in parsed.pages] == list(range(1, parsed.page_count + 1))
    assert parsed.char_count > 180

# 验证文字版 PDF 准确保留页码（page_no）和文本块坐标框（bbox=[x0,y0,x1,y1]），
# 供前端原文高亮定位溯源用，且确认绝不误触发 OCR（call_count == 0）
def test_parse_text_pdf_preserves_page_numbers_and_bboxes_without_ocr() -> None:
    content = _build_text_pdf_bytes(
        pages=[
            [
                "Finance Lease Contract No. FL-2026-0088",
                "Principal Amount: CNY 1,200,000.00",
            ],
            [
                "Lease Term: 2026-01-01 to 2028-12-31",
                "Annual Interest Rate: 5.25%",
            ],
        ]
    )
    fake_ocr = FakeOcrEngine()
    service = DocumentParserService(ocr_engine=fake_ocr)

    parsed = service.parse(content, document_id=1003, file_name="lease_contract_01.pdf")

    assert parsed.document_id == 1003
    assert parsed.is_scanned is False
    assert parsed.page_count == 2
    assert fake_ocr.call_count == 0
    assert [page.page_no for page in parsed.pages] == [1, 2]
    assert "FL-2026-0088" in parsed.pages[0].text
    assert "5.25%" in parsed.pages[1].text
    assert parsed.char_count == sum(len(page.text) for page in parsed.pages)
    for page in parsed.pages:
        assert len(page.blocks) >= 1
        for expected_idx, block in enumerate(page.blocks):
            assert block.block_index == expected_idx
            assert block.bbox is not None
            assert len(block.bbox) == 4
            x0, y0, x1, y1 = block.bbox
            assert x1 > x0
            assert y1 > y0

# 验证无文本层的扫描 PDF 会自动触发 OCR（每页调 1 次），标 is_scanned=True，
# 并将 OCR 识别出的文字、1-based 页码 page_no 和文本框坐标 bbox 完整保留
def test_parse_scanned_pdf_triggers_ocr_and_preserves_page_numbers_and_bboxes() -> None:
    content = _build_scanned_pdf_bytes(
        [
            "SCAN PAGE ONE CONTRACT 2026",
            "SCAN PAGE TWO PRINCIPAL 1200000",
        ]
    )
    fake_ocr = FakeOcrEngine(
        responses=[
            [OcrLine(text="融资租赁合同编号 FL-SCAN-01", bbox=[48.0, 96.0, 512.0, 144.0])],
            [OcrLine(text="租赁本金人民币120万元整", bbox=[48.0, 120.0, 480.0, 168.0])],
        ]
    )
    service = DocumentParserService(ocr_engine=fake_ocr)

    parsed = service.parse(content, document_id=1004, file_name="scanned_lease.pdf")

    assert parsed.document_id == 1004
    assert parsed.is_scanned is True
    assert parsed.page_count == 2
    assert fake_ocr.call_count == 2
    assert all(len(img) > 0 for img in fake_ocr.received_images)
    assert [page.page_no for page in parsed.pages] == [1, 2]
    assert "FL-SCAN-01" in parsed.pages[0].text
    assert "120万元" in parsed.pages[1].text
    for page in parsed.pages:
        assert len(page.blocks) == 1
        assert page.blocks[0].bbox is not None
        assert len(page.blocks[0].bbox) == 4

# 测试在混合pdf上是不是只在扫描页用到了ocr
def test_parse_mixed_pdf_runs_ocr_only_on_scanned_pages() -> None:
    content = _build_mixed_pdf_bytes(
        text_page_lines=[
            "Page 1 Native Text Layer For Financial Lease Contract",
            "Contract ID: FL-MIXED-2026",
        ],
        scanned_page_text="SIGNED PAGE 2 AMOUNT 880000",
    )
    fake_ocr = FakeOcrEngine(
        responses=[
            [OcrLine(text="签署页 租赁本金 880000 元", bbox=[60.0, 100.0, 460.0, 150.0])],
        ]
    )
    service = DocumentParserService(ocr_engine=fake_ocr)

    parsed = service.parse(content, document_id=1005, file_name="mixed_contract.pdf")

    assert parsed.is_scanned is True
    assert parsed.page_count == 2
    assert fake_ocr.call_count == 1
    assert "FL-MIXED-2026" in parsed.pages[0].text
    assert "880000" in parsed.pages[1].text

# 测试使用真实的rapidocr来解析扫描版pdf文件
def test_parse_scanned_pdf_with_real_rapidocr_engine() -> None:
    content = _build_scanned_pdf_bytes(["CONTRACT 2026 AMOUNT 1200000"])
    service = DocumentParserService(ocr_engine=RapidOcrEngine())

    parsed = service.parse(content, document_id=1006, file_name="real_scan.pdf")

    assert parsed.is_scanned is True
    assert parsed.page_count == 1
    assert parsed.pages[0].page_no == 1
    recognized = parsed.pages[0].text.upper()
    assert "CONTRACT" in recognized
    assert "1200000" in recognized
    assert len(parsed.pages[0].blocks) >= 1
    assert parsed.pages[0].blocks[0].bbox is not None

# 测试是否会reject空文件
@pytest.mark.parametrize("file_name", ["empty.pdf", "empty.docx"])
def test_parse_rejects_empty_file(file_name: str) -> None:
    service = DocumentParserService(ocr_engine=FakeOcrEngine())

    with pytest.raises(ValidationError) as exc_info:
        service.parse(b"", document_id=2001, file_name=file_name)

    assert exc_info.value.code == "VALIDATION_ERROR"
    assert exc_info.value.status_code == 400

# 测试看是否会reject不支持扩展名的文件
@pytest.mark.parametrize("file_name", ["notes.txt", "legacy.doc", "no_extension", ".pdf"])
def test_parse_rejects_unsupported_extension(file_name: str) -> None:
    service = DocumentParserService(ocr_engine=FakeOcrEngine())

    with pytest.raises(ValidationError) as exc_info:
        service.parse(b"sample content", document_id=2002, file_name=file_name)

    assert exc_info.value.code == "VALIDATION_ERROR"
    assert exc_info.value.status_code == 400

# 测试是否会reject过大的文件
def test_parse_rejects_oversized_file_and_defaults_to_30mb() -> None:
    default_service = DocumentParserService(ocr_engine=FakeOcrEngine())
    assert default_service.max_file_size_bytes == 30 * 1024 * 1024

    small_limit_service = DocumentParserService(
        ocr_engine=FakeOcrEngine(),
        max_file_size_bytes=1024,
    )
    with pytest.raises(ValidationError) as exc_info:
        small_limit_service.parse(b"x" * 1025, document_id=2003, file_name="huge.pdf")

    assert exc_info.value.code == "VALIDATION_ERROR"
    assert exc_info.value.status_code == 400


# 验证损坏/畸形文件（corrupted 指损坏而非冲突，如乱码硬改后缀或传输截断）
# without crashing：底层解析库抛异常时必须兜底转成规范的 ValidationError(400)，
# 绝不能未捕获异常导致服务崩溃（HTTP 500）
@pytest.mark.parametrize("file_name", ["corrupted.pdf", "corrupted.docx"])
def test_parse_rejects_corrupted_file_without_crashing(file_name: str) -> None:
    service = DocumentParserService(ocr_engine=FakeOcrEngine())

    with pytest.raises(ValidationError) as exc_info:
        service.parse(b"not-a-valid-binary-document", document_id=2004, file_name=file_name)

    assert exc_info.value.code == "VALIDATION_ERROR"
    assert exc_info.value.status_code == 400

# 验证 HTTP 内部接口 POST /internal/v1/documents/parse（模拟 Java 传文件过来）
# 不仅能解析出 PDF/DOCX 文本，而且返回 JSON 严格对齐 SPEC.md 的统一响应信封
# （{"success": true, "data": {document_id, page_count, char_count, is_scanned, pages}}）
def test_internal_parse_endpoint_returns_spec_envelope_for_pdf_and_docx() -> None:
    client = TestClient(app)
    pdf_bytes = _build_text_pdf_bytes([["Contract No. FL-API-001", "Amount: 500000"]])
    docx_bytes = _build_docx_bytes(["投研摘要：2026年营业收入同比增长18.5%"])

    pdf_resp = client.post(
        "/internal/v1/documents/parse",
        data={"document_id": "3001", "file_name": "contract_api.pdf"},
        files={"file": ("contract_api.pdf", pdf_bytes, "application/pdf")},
    )
    assert pdf_resp.status_code == 200
    pdf_body = pdf_resp.json()
    assert pdf_body["success"] is True
    assert pdf_body["data"]["document_id"] == 3001
    assert pdf_body["data"]["page_count"] == 1
    assert pdf_body["data"]["is_scanned"] is False
    assert pdf_body["data"]["char_count"] > 0
    assert pdf_body["data"]["pages"][0]["page_no"] == 1
    assert "FL-API-001" in pdf_body["data"]["pages"][0]["text"]
    assert len(pdf_body["data"]["pages"][0]["blocks"]) >= 1

    docx_resp = client.post(
        "/internal/v1/documents/parse",
        data={"document_id": "3002", "file_name": "research_api.docx"},
        files={
            "file": (
                "research_api.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert docx_resp.status_code == 200
    docx_body = docx_resp.json()
    assert docx_body["success"] is True
    assert docx_body["data"]["document_id"] == 3002
    assert docx_body["data"]["page_count"] == 1
    assert docx_body["data"]["is_scanned"] is False
    assert "18.5%" in docx_body["data"]["pages"][0]["text"]


@pytest.mark.parametrize(
    ("file_name", "payload"),
    [
        ("empty.pdf", b""),
        ("unsupported.txt", b"hello world"),
        ("broken.pdf", b"corrupted pdf payload"),
    ],
)
# 验证 HTTP 内部接口在收到空文件/不支持后缀/损坏文件时，
# 统一返回 HTTP 400 + 规范错误信封
# （{"success": false, "error": {"code": "VALIDATION_ERROR", ...}}），
# 而不是 FastAPI 默认的 422/500，便于 Java 后端按错误码统一处理
def test_internal_parse_endpoint_returns_400_error_envelope(
    file_name: str,
    payload: bytes,
) -> None:
    client = TestClient(app)

    response = client.post(
        "/internal/v1/documents/parse",
        data={"document_id": "3003", "file_name": file_name},
        files={"file": (file_name, payload, "application/octet-stream")},
    )

    assert response.status_code == 400
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert isinstance(body["error"]["message"], str)
    assert body["error"]["message"]
