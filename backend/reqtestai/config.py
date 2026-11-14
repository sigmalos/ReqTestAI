"""全局配置：从项目根目录的 .env 读取 LLM 网关与运行参数。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = PROJECT_ROOT / "data"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
DATASET_DIR = PROJECT_ROOT / "experiments" / "datasets"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        protected_namespaces=(),
    )

    model_base_url: str = ""
    model_api_key: str = ""
    model_name: str = "DeepSeek-V4.1-Flash"
    judge_model_name: str = ""

    llm_temperature: float = 0.2
    llm_thinking: bool = False  # 是否开启模型的深度思考；结构化抽取任务关闭可显著节省 token
    llm_concurrency: int = 4
    llm_timeout: float = 180.0
    max_repair_attempts: int = 2
    coverage_max_rounds: int = 2

    database_url: str = f"sqlite:///{DATA_DIR / 'reqtestai.db'}"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def openai_base_url(self) -> str:
        """OpenAI SDK 需要以 /v1 结尾的地址；兼容用户只填写网关根地址的情况。"""
        url = self.model_base_url.rstrip("/")
        if url and not url.endswith("/v1"):
            url += "/v1"
        return url

    @property
    def judge_model(self) -> str:
        return self.judge_model_name or self.model_name


@lru_cache
def get_settings() -> Settings:
    return Settings()
