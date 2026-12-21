from pydantic import BaseModel, Field

"""约定了不同类型文件解析后的统计信息和输出格式"""
"""ParsedDocument->ParsedPage->ParsedBlock"""


class ParsedBlock(BaseModel):
    """单页内的一个文本块（段落、表格行或 OCR 识别行）。"""

    # 页内顺序号（0-based）
    block_index: int = Field(ge=0)
    text: str
    # PDF / OCR 为 [x0, y0, x1, y1] 页面坐标系矩形框；DOCX 无固定版式坐标，为 None
    bbox: list[float] | None = None


class ParsedPage(BaseModel):
    """单页结构化解析结果，供下游分块、引用溯源与前端原文定位。"""

    # 1-based 页码，与合同/研报 [p.X] 引用格式一致
    page_no: int = Field(ge=1)
    text: str
    blocks: list[ParsedBlock] = Field(default_factory=list)


class ParsedDocument(BaseModel):
    """整份文档解析结果，严格对齐 SPEC.md §3.2 返回契约。"""

    document_id: int
    page_count: int = Field(ge=0)
    # 全部页面文本总字符数，供后续 T3 动态阈值分流（短文直抽 vs 长文混合检索）使用
    char_count: int = Field(ge=0)
    # 只要文档中至少有一页触发了 OCR，即标记为 True
    is_scanned: bool = False
    pages: list[ParsedPage] = Field(default_factory=list)
