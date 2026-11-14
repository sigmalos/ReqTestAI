"""OpenAI 兼容的 LLM 客户端。

国内主流模型网关（DeepSeek、Qwen、GLM、Kimi 等）均兼容 OpenAI Chat Completions 协议，
因此本工具只依赖该协议，通过 MODEL_BASE_URL / MODEL_API_KEY / MODEL_NAME 切换模型。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Protocol

from openai import AsyncOpenAI, BadRequestError

from ..config import Settings, get_settings


@dataclass
class LLMResponse:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0


@dataclass
class CallRecord:
    """一次 LLM 调用的统计信息，用于实验中的耗时与 token 分析。"""

    stage: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    attempts: int
    success: bool
    error: str = ""


class ChatModel(Protocol):
    """LLM 抽象接口；测试中用 FakeLLM 替换真实模型。"""

    model: str
    records: list[CallRecord]

    async def chat(
        self, messages: list[dict], *, stage: str, json_mode: bool = True,
        temperature: float | None = None,
    ) -> LLMResponse: ...


@dataclass
class LLMClient:
    base_url: str
    api_key: str
    model: str
    temperature: float = 0.2
    timeout: float = 180.0
    concurrency: int = 4
    thinking: bool = False
    records: list[CallRecord] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._client = AsyncOpenAI(base_url=self.base_url, api_key=self.api_key or "EMPTY",
                                   timeout=self.timeout, max_retries=2)
        self._sem = asyncio.Semaphore(max(1, self.concurrency))
        self._json_supported = True
        self._extra_supported = True

    def _thinking_body(self) -> dict:
        """不同厂商关闭/开启深度思考的参数不同，这里按模型名称适配。"""
        name = self.model.lower()
        if "qwen" in name:
            return {"enable_thinking": self.thinking}
        if any(k in name for k in ("deepseek", "glm", "kimi")):
            return {"thinking": {"type": "enabled" if self.thinking else "disabled"}}
        return {}

    @classmethod
    def from_settings(cls, settings: Settings | None = None, model: str | None = None) -> "LLMClient":
        s = settings or get_settings()
        return cls(base_url=s.openai_base_url, api_key=s.model_api_key, model=model or s.model_name,
                   temperature=s.llm_temperature, timeout=s.llm_timeout, concurrency=s.llm_concurrency,
                   thinking=s.llm_thinking)

    def with_model(self, model: str) -> "LLMClient":
        """共享调用记录、仅切换模型名称（用于裁判模型等）。"""
        clone = LLMClient(self.base_url, self.api_key, model, self.temperature, self.timeout,
                          self.concurrency, self.thinking, self.records)
        return clone

    async def chat(self, messages: list[dict], *, stage: str, json_mode: bool = True,
                   temperature: float | None = None) -> LLMResponse:
        kwargs: dict = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
        }
        if json_mode and self._json_supported:
            kwargs["response_format"] = {"type": "json_object"}
        extra = self._thinking_body() if self._extra_supported else {}
        if extra:
            kwargs["extra_body"] = extra
        async with self._sem:
            start = time.perf_counter()
            for _ in range(3):
                try:
                    resp = await self._client.chat.completions.create(**kwargs)
                    break
                except BadRequestError as exc:
                    msg = str(exc).lower()
                    # 个别模型不支持 response_format / thinking 参数时逐项降级
                    if "response_format" in kwargs and "response_format" in msg:
                        self._json_supported = False
                        kwargs.pop("response_format")
                    elif "extra_body" in kwargs:
                        self._extra_supported = False
                        kwargs.pop("extra_body")
                    else:
                        raise
            else:
                raise RuntimeError("LLM 请求参数降级后仍然失败")
            latency = int((time.perf_counter() - start) * 1000)
        usage = resp.usage
        return LLMResponse(
            text=resp.choices[0].message.content or "",
            model=resp.model or self.model,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
            latency_ms=latency,
        )

    async def list_models(self) -> list[str]:
        page = await self._client.models.list()
        return sorted(m.id for m in page.data)
