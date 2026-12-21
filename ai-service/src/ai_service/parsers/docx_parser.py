import io
from zipfile import BadZipFile

import docx
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from ai_service.core.exceptions import ValidationError
from ai_service.schemas.document import ParsedBlock, ParsedDocument, ParsedPage

# OOXML 标准命名空间标签名，用于按文档原始顺序遍历正文段落、表格与分页符
_P_TAG = qn("w:p")
_TBL_TAG = qn("w:tbl")
_BR_TAG = qn("w:br")
_TYPE_ATTR = qn("w:type")


class DocxParser:
    """Word (.docx) 解析器：保留段落与表格的真实阅读顺序，支持分页符与字数估算分页。"""

    def __init__(self, *, chars_per_page: int = 1800) -> None:
        self.chars_per_page = max(1, chars_per_page)

    def parse(self, content: bytes, *, document_id: int, file_name: str) -> ParsedDocument:
        try:
            # 直接从内存字节流加载
            document = docx.Document(io.BytesIO(content))
        except (PackageNotFoundError, BadZipFile, KeyError, ValueError, OSError) as exc:
            # 损坏 zip、缺部件或乱码伪造的 .docx 统一转为 HTTP 400 校验异常
            raise ValidationError(
                "Invalid or corrupted DOCX file.",
                details={"file_name": file_name},
            ) from exc
        except Exception as exc:
            raise ValidationError(
                "Failed to parse DOCX file.",
                details={"file_name": file_name},
            ) from exc

        # raw_pages 是 list[list[str]]，二维结构为“页 × 块（完整段落或单行表格）”，不是“段 × run”
        # - has_explicit_breaks=True：按分页符拆成多页，如 [["p1段1", "p1段2"], ["p2段3", "表行1"]]
        # - has_explicit_breaks=False：全文未切页，全在唯一 1 页里，如 [["段1", "段2", "表行1"]]
        raw_pages, has_explicit_breaks = self._extract_blocks_in_order(document)
        if not has_explicit_breaks:
            # Word 本身不存渲染页码：无显式分页符时，按字数阈值自动估算切分多页
            # 将二维（通常外层仅 1 页）展开成全文文本块的一维 list[str]，供下方按字数重新分桶
            all_blocks = [block for page_blocks in raw_pages for block in page_blocks]

            # 经过最大字符数分桶处理后生成最终的 page_groups（list[list[str]]）
            page_groups = self._estimate_pages(all_blocks)
        else:
            # 存在显式分页符时按作者分页切分，并过滤纯分页符产生的空页
            # 这是浅拷贝过滤（新建外层 list，内层 group 复用原引用），后续只读不改故无需深拷贝
            page_groups = [group for group in raw_pages if group]

        # page_groups 也是 list[list[str]]（页 × 块）
        if not page_groups:
            # 空白文件的话造一个空白pages
            pages = [ParsedPage(page_no=1, text="", blocks=[])]
        else:
            pages = [
                ParsedPage(
                    page_no=page_no,
                    text="\n".join(group),
                    blocks=[
                        # .docx 无固定页面坐标，bbox 统一置 None
                        ParsedBlock(block_index=idx, text=block_text, bbox=None)
                        for idx, block_text in enumerate(group)
                    ],
                )
                for page_no, group in enumerate(page_groups, start=1)
            ]

        char_count = sum(len(page.text) for page in pages)

        # 最终得到解析后的pages
        return ParsedDocument(
            document_id=document_id,
            page_count=len(pages),
            char_count=char_count,
            is_scanned=False,
            pages=pages,
        )

    def _extract_blocks_in_order(
        self,
        document: docx.document.Document,
    ) -> tuple[list[list[str]], bool]:
        """按 body XML 子节点顺次提取段落与表格，避免 python-docx 默认把表格与段落割裂。"""
        pages: list[list[str]] = []
        current_blocks: list[str] = []
        has_explicit_breaks = False

        body = document.element.body
        for child in body:

            if child.tag == _P_TAG:
                # 处理paragraph
                paragraph = Paragraph(child, document)

                # 情况 1：段落样式勾选了“段前分页”
                if paragraph.paragraph_format.page_break_before:
                    has_explicit_breaks = True

                    # current_blocks 累计的是“从上一个分页符到现在”当前整页的全部段落/表格行，
                    # 遇到段前分页时先将这一整页结算入 pages（list[list[str]]），再清空开启新页
                    if current_blocks:
                        pages.append(current_blocks)
                        current_blocks = []

                # 情况 2：检查段落内部是否包含显式分页符 <w:br w:type="page"/>
                has_inline_break = any(
                    br.get(_TYPE_ATTR) == "page" for br in child.findall(f".//{_BR_TAG}")
                )
                if not has_inline_break:
                    # 无行内分页符时直接取整段 paragraph.text 存入 current_blocks，
                    # 既不按 run 拆散，又能完整保留超链接等非 run 文本
                    text = paragraph.text.strip()
                    if text:
                        current_blocks.append(text)
                    continue

                # has_inline_break 为 True 时，逐 run 切分，确保分页符前后文字归属不同页
                has_explicit_breaks = True
                run_buffer: list[str] = []
                for run in paragraph.runs:
                    if run.text:
                        run_buffer.append(run.text)
                    run_has_break = any(
                        br.get(_TYPE_ATTR) == "page" for br in run._r.findall(f".//{_BR_TAG}")
                    )
                    if run_has_break:
                        segment = "".join(run_buffer).strip()
                        if segment:
                            current_blocks.append(segment)
                        run_buffer.clear()
                        # 遇到行内分页符：把当前整页累计的 current_blocks 结算入 pages 并开启新页
                        if current_blocks:
                            pages.append(current_blocks)
                            current_blocks = []

                # 分页符后面的尾部文字尚未遇到下一个分页符，先暂存进新一页的 current_blocks，
                # 因为后面的 child（段落或表格）可能与它属于同一页
                trailing = "".join(run_buffer).strip()
                if trailing:
                    current_blocks.append(trailing)

            elif child.tag == _TBL_TAG:
                # 处理table
                # 将表格按行提取为 "列1 | 列2" 文本块，便于后续抽取与检索
                table = Table(child, document)
                for row in table.rows:
                    row_text = self._extract_table_row(row)
                    if row_text:
                        current_blocks.append(row_text)

        if current_blocks:
            pages.append(current_blocks)

        return pages, has_explicit_breaks

    @staticmethod
    def _extract_table_row(row: docx.table._Row) -> str:
        """提取单行表格单元格文本，并通过底层 _tc 节点去重防止合并单元格重复读取。"""
        seen_cell_ids: set[int] = set()
        cells: list[str] = []
        for cell in row.cells:
            cell_id = id(cell._tc)
            if cell_id in seen_cell_ids:
                continue
            seen_cell_ids.add(cell_id)
            cleaned = " ".join(cell.text.split())
            if cleaned:
                cells.append(cleaned)
        return " | ".join(cells)

    def _estimate_pages(self, blocks: list[str]) -> list[list[str]]:
        """按每页最大估算字符数贪心分桶，保证单块文本不被从中间硬截断。"""
        if not blocks:
            return []

        estimated: list[list[str]] = []
        current_group: list[str] = []
        current_chars = 0

        for text in blocks:
            # 不会破坏分段结构，恰恰是为了保护分段完整性：
            # text 是一整段/一整行，超限时把这一整段完整放到下一页开头，绝不从段落中间硬截断；
            # 若单个超长段本身超过上限，因为要求 current_group 非空才切页，它也会完整独占一页
            if current_group and current_chars + len(text) > self.chars_per_page:
                estimated.append(current_group)
                current_group = [text]
                current_chars = len(text)
            else:
                current_group.append(text)
                current_chars += len(text)

        if current_group:
            estimated.append(current_group)

        return estimated
