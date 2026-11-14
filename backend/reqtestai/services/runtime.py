"""运行期设置（当前模型等）与 LLM 工厂；测试时可替换 ``llm_factory``。"""

from __future__ import annotations

import json
from collections.abc import Callable

from pydantic import BaseModel

from ..config import DATA_DIR, get_settings
from ..llm.client import ChatModel, LLMClient

_SETTINGS_FILE = DATA_DIR / "runtime_settings.json"


class RuntimeSettings(BaseModel):
    model: str
    thinking: bool = False
    max_repair_attempts: int = 2
    coverage_max_rounds: int = 2


def _default() -> RuntimeSettings:
    s = get_settings()
    return RuntimeSettings(model=s.model_name, thinking=s.llm_thinking, max_repair_attempts=s.max_repair_attempts,
                           coverage_max_rounds=s.coverage_max_rounds)


_current: RuntimeSettings | None = None


def current_settings() -> RuntimeSettings:
    global _current
    if _current is None:
        _current = _default()
        try:
            if _SETTINGS_FILE.exists():
                _current = RuntimeSettings.model_validate({**_current.model_dump(),
                                                           **json.loads(_SETTINGS_FILE.read_text("utf-8"))})
        except Exception:
            pass
    return _current


def update_settings(**changes) -> RuntimeSettings:
    global _current
    _current = current_settings().model_copy(update={k: v for k, v in changes.items() if v is not None})
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _SETTINGS_FILE.write_text(_current.model_dump_json(indent=2), "utf-8")
    except OSError:
        pass
    return _current


def _default_factory(model: str | None = None) -> ChatModel:
    rt = current_settings()
    client = LLMClient.from_settings(model=model or rt.model)
    client.thinking = rt.thinking
    return client


llm_factory: Callable[[str | None], ChatModel] = _default_factory


def make_llm(model: str | None = None) -> ChatModel:
    return llm_factory(model)
