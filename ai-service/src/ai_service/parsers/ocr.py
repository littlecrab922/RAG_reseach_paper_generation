from threading import Lock
from typing import Any, Protocol

from pydantic import BaseModel, Field


class OcrLine(BaseModel):
    """OCR 单行识别结果，bbox 为图像像素坐标系下的矩形框 [x0, y0, x1, y1]。"""

    text: str
    bbox: list[float] = Field(min_length=4, max_length=4)


class OcrEngine(Protocol):
    """OCR 抽象协议：通过依赖注入隔离底层模型，单测可无缝替换为 FakeOcrEngine。"""

    def extract(self, image_bytes: bytes) -> list[OcrLine]: ...


class RapidOcrEngine:
    """纯 CPU 轻量 RapidOCR（ONNX Runtime）封装，采用线程安全懒加载。"""

    def __init__(self) -> None:
        self._engine: Any | None = None
        # 保护 FastAPI 线程池并发请求下的首次模型初始化，避免重复加载 ONNX 会话
        self._lock = Lock()

    def _get_engine(self) -> Any:
        # 双重检查锁（Double-Checked Locking）：仅在首次真正遇到扫描件时才加载模型
        if self._engine is None:
            with self._lock:
                if self._engine is None:

                    # 延迟导入（Lazy Import） 优化
                    # 首次遇扫描件时才按需加载，且只加载一次：配合外面的双重检查锁，
                    # 只有第一次真遇到扫描页调 _get_engine() 时才导入并初始化；
                    # 之后 Python 的 sys.modules 会缓存模块、self._engine 会复用实例，
                    # 后续扫描请求零重复开销。
                    from rapidocr import RapidOCR

                    self._engine = RapidOCR()
        return self._engine

    def extract(self, image_bytes: bytes) -> list[OcrLine]:
        engine = self._get_engine()
        result = engine(image_bytes)
        # 空白图或未检出文字时 RapidOCR 会返回空结果，直接安全返回空列表
        if result is None or result.txts is None or result.boxes is None:
            return []

        lines: list[OcrLine] = []
        for box, raw_text in zip(result.boxes, result.txts, strict=False):
            text = str(raw_text).strip()
            if not text:
                continue
            # RapidOCR 输出四点多边形 [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]，
            # 统一外接矩形归一化为 [x0, y0, x1, y1] 以便下游与 PyMuPDF 格式一致
            xs = [float(point[0]) for point in box]
            ys = [float(point[1]) for point in box]
            bbox = [
                round(min(xs), 2),
                round(min(ys), 2),
                round(max(xs), 2),
                round(max(ys), 2),
            ]
            lines.append(OcrLine(text=text, bbox=bbox))
        return lines
