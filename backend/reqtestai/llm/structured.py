"""结构化输出与反馈修正机制（选题报告图 5-1）。

流程：调用 LLM → 解析 JSON → Pydantic 结构校验 → 语义校验（编号唯一、引用有效等）
→ 若失败，把错误信息回填到对话中要求模型修正，最多 k 次；
超过上限仍有语义错误的结果会带着 ``unresolved_errors`` 返回，由调用方标记并转人工处理；
若连 JSON/结构都无法通过，则抛出 :class:`StructuredOutputError`。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from pydantic import BaseModel, ValidationError

from .client import CallRecord, ChatModel

T = TypeVar("T", bound=BaseModel)

SemanticCheck = Callable[[T], list[str]]


class StructuredOutputError(RuntimeError):
    def __init__(self, stage: str, errors: list[str], raw: str = "") -> None:
        super().__init__(f"[{stage}] 结构化输出校验失败：{'; '.join(errors[:5])}")
        self.stage = stage
        self.errors = errors
        self.raw = raw


@dataclass
class StructuredResult(Generic[T]):
    value: T
    attempts: int
    unresolved_errors: list[str] = field(default_factory=list)

    @property
    def needs_manual(self) -> bool:
        return bool(self.unresolved_errors)


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str):
    """从模型输出中提取 JSON；容忍 markdown 代码块与前后说明文字。"""
    text = text.strip()
    if not text:
        raise ValueError("模型输出为空")
    m = _FENCE.search(text)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # 截取第一个 { 到最后一个 } 之间的内容
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        raise ValueError("输出中未找到 JSON 对象")
    start = min(starts)
    end = max(text.rfind("}"), text.rfind("]"))
    candidate = text[start : end + 1]
    # 去掉对象/数组末尾多余的逗号
    candidate = re.sub(r",\s*([}\]])", r"\1", candidate)
    return json.loads(candidate)


def format_validation_error(exc: ValidationError) -> list[str]:
    errors = []
    for err in exc.errors()[:15]:
        loc = ".".join(str(p) for p in err["loc"])
        errors.append(f"字段 {loc or '(根)'}：{err['msg']}")
    return errors


def schema_for_prompt(schema: type[BaseModel]) -> str:
    """生成供 Prompt 使用的紧凑 JSON Schema。"""
    raw = schema.model_json_schema()

    def strip(node):
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k not in ("title",)}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    return json.dumps(strip(raw), ensure_ascii=False, separators=(",", ":"))


async def generate_structured(
    llm: ChatModel,
    *,
    stage: str,
    messages: list[dict],
    schema: type[T],
    check: SemanticCheck | None = None,
    max_repair: int = 2,
    temperature: float | None = None,
) -> StructuredResult[T]:
    convo = list(messages)
    attempts = 0
    last_errors: list[str] = []
    history: list[str] = []
    last_value: T | None = None
    last_raw = ""
    prompt_tokens = completion_tokens = latency = 0
    model_name = getattr(llm, "model", "")

    def record(success: bool, error: str = "") -> None:
        llm.records.append(CallRecord(stage, model_name, prompt_tokens, completion_tokens, latency,
                                      attempts, success, error))

    while attempts <= max_repair:
        attempts += 1
        try:
            resp = await llm.chat(convo, stage=stage, json_mode=True, temperature=temperature)
        except Exception as exc:  # 网络/鉴权等错误不进入修正回路
            record(False, f"{type(exc).__name__}: {exc}")
            raise
        prompt_tokens += resp.prompt_tokens
        completion_tokens += resp.completion_tokens
        latency += resp.latency_ms
        model_name = resp.model or model_name
        last_raw = resp.text

        try:
            data = extract_json(resp.text)
            if isinstance(data, list):  # 模型直接输出数组时，包装到 schema 的第一个列表字段
                list_field = next(iter(schema.model_fields))
                data = {list_field: data}
            value = schema.model_validate(data)
        except (ValueError, ValidationError) as exc:
            last_errors = (format_validation_error(exc) if isinstance(exc, ValidationError)
                           else [f"JSON 解析失败：{exc}"])
            last_value = None
        else:
            last_value = value
            last_errors = check(value) if check else []
            if not last_errors:
                record(True, ("repaired: " + "; ".join(history[:3])) if history else "")
                return StructuredResult(value, attempts)
        history.extend(last_errors[:2])

        if attempts > max_repair:
            break
        convo = [
            *convo,
            {"role": "assistant", "content": resp.text[:12000]},
            {"role": "user", "content": (
                "你的输出未通过校验，错误如下：\n- " + "\n- ".join(last_errors)
                + "\n请修正上述问题，并重新输出完整的 JSON（不要输出任何解释文字）。"
            )},
        ]

    if last_value is not None:
        record(True, "unresolved: " + "; ".join(last_errors[:3]))
        return StructuredResult(last_value, attempts, last_errors)
    record(False, "; ".join(last_errors[:3]))
    raise StructuredOutputError(stage, last_errors, last_raw)
