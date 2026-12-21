from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="AI_",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "RAG AI Service"
    app_version: str = "0.1.0"
    environment: Literal["local", "development", "test", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # 可选的内部共享令牌（对应 AI_INTERNAL_TOKEN）：
    # 本地默认空串不拦截，线上配置后要求请求头携带匹配的 X-Internal-Token
    internal_token: str = ""

    # 文档解析可调阈值（均支持通过 AI_* 环境变量覆盖）：
    # 运行 Web 服务时由 documents.py 的 get_parser_service() 读出并注入 DocumentParserService；
    # service.py 不直接 import get_settings() 是为了与全局环境变量解耦（方便单测直传参数），
    # service.py 里的默认参数仅作独立实例化时的兜底值
    max_file_size_bytes: int = 30 * 1024 * 1024
    scanned_char_threshold: int = 20
    docx_chars_per_page: int = 1800
    pdf_render_dpi: int = 200


@lru_cache
def get_settings() -> Settings:
    return Settings()

