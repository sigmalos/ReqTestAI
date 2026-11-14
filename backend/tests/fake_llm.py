"""确定性的 FakeLLM：根据阶段（stage）与 Prompt 内容返回预置的 JSON，单元测试不消耗 token。"""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from reqtestai.llm.client import CallRecord, LLMResponse

LIBRARY_TEXT = """图书借阅系统：
1. 用户可以借阅图书。
2. 每个用户最多借阅 5 本图书。
3. 图书库存不足时不允许借阅。
4. 逾期归还需要缴纳罚款。"""

ANALYSIS = {
    "system_name": "图书借阅系统",
    "requirements": [
        {"id": "REQ-001", "title": "借阅图书", "type": "functional", "description": "用户可以借阅图书",
         "preconditions": [{"content": "用户已登录", "certainty": "inferred"}],
         "expected_behavior": ["借阅成功并生成借阅记录"], "source_text": "用户可以借阅图书"},
        {"id": "REQ-002", "title": "借阅数量上限", "type": "constraint", "description": "每个用户最多借阅5本图书",
         "inputs": [{"name": "当前借阅数量", "data_type": "integer", "min_value": 0, "max_value": 5}],
         "constraints": ["当前借阅数量不得超过5本"], "expected_behavior": ["未超上限时允许借阅"],
         "depends_on": ["REQ-001"], "source_text": "每个用户最多借阅 5 本图书"},
        {"id": "REQ-003", "title": "库存约束", "type": "business_rule", "description": "图书库存不足时不允许借阅",
         "business_rules": ["库存为0时拒绝借阅"], "expected_behavior": ["库存不足时拒绝借阅"],
         "source_text": "图书库存不足时不允许借阅"},
        {"id": "REQ-004", "title": "逾期罚款", "type": "business_rule", "description": "逾期归还需要缴纳罚款",
         "business_rules": [{"content": "罚款计算方式未说明", "certainty": "to_confirm"}],
         "expected_behavior": ["逾期归还时产生罚款"], "source_text": "逾期归还需要缴纳罚款",
         "open_questions": ["罚款按天还是按小时计算？"]},
    ],
}

QUALITY = {"issues": [
    {"requirement_id": "REQ-004", "type": "完整性", "severity": "high", "description": "未明确罚款计算方式",
     "evidence": "逾期归还需要缴纳罚款", "clarification_questions": ["罚款是否按逾期天数计算？", "每天罚款金额是多少？"]},
    {"requirement_id": "REQ-003", "type": "ambiguity", "description": "“库存不足”的判定标准不明确",
     "clarification_questions": ["库存为 0 才算不足吗？"]},
]}


def _req_id(text: str) -> str:
    m = re.search(r'"id":"(REQ-\d{3})"', text)
    return m.group(1) if m else "REQ-001"


def scenario_reply(text: str) -> dict:
    rid = _req_id(text.split("目标需求：", 1)[-1])
    return {"scenarios": [
        {"requirement_ids": [rid], "type": "normal", "design_method": "等价类划分", "title": f"{rid} 正常流程",
         "conditions": ["条件全部满足"], "expected_outcome": "操作成功", "basis": "需求描述"},
        {"requirement_ids": [rid], "type": "exception", "design_method": "错误推测", "title": f"{rid} 前置条件不满足",
         "conditions": ["用户未登录"], "expected_outcome": "待确认：拒绝操作", "certainty": "to_confirm"},
    ]}


def testcase_reply(text: str) -> dict:
    rid = _req_id(text.split("结构化需求：", 1)[-1])
    scs = list(dict.fromkeys(re.findall(r"SC-\d{3}-\d{2}", text)))
    cases = []
    for i, sc in enumerate(scs):
        cases.append({"title": f"{rid} 用例 {i + 1}", "requirement_ids": [rid], "scenario_id": sc,
                      "type": "normal" if i == 0 else "exception", "preconditions": ["系统可用"],
                      "steps": [f"执行 {rid} 的操作 {i}"], "test_data": {"输入": str(i)},
                      "expected_result": f"结果 {i}", "priority": "高"})
    return {"test_cases": cases}


def review_reply(text: str) -> dict:
    rid = _req_id(text.split("结构化需求：", 1)[-1])
    return {"reviews": [{"case_id": "C1", "consistent": True, "certainty": "confirmed"}],
            "supplementary_cases": [] if rid != "REQ-002" else [
                {"title": "借阅数量为5时再借阅", "requirement_ids": ["REQ-002"], "type": "boundary",
                 "steps": ["当前已借 5 本，再借 1 本"], "test_data": [{"name": "当前借阅数量", "value": "5"}],
                 "expected_result": "借阅失败"}]}


def supplement_reply(text: str) -> dict:
    rid = _req_id(text.split("结构化需求：", 1)[-1])
    types = re.findall(r"(normal|boundary|exception|business_rule|combination)\(", text.split("结构化需求", 1)[0])
    return {"test_cases": [
        {"title": f"{rid} 补充 {t}", "requirement_ids": [rid], "type": t, "steps": [f"补充步骤 {t}"],
         "test_data": {"值": t}, "expected_result": f"补充结果 {t}"} for t in types]}


def direct_reply(_: str) -> dict:
    return {"test_cases": [
        {"title": "借阅图书", "requirement_ids": ["REQ-001"], "type": "normal", "steps": ["借阅"],
         "expected_result": "成功"},
        {"title": "超过5本", "requirement_ids": ["REQ-002"], "type": "boundary", "steps": ["借第6本"],
         "expected_result": "失败"},
    ]}


DEFAULT_HANDLERS: dict[str, Callable[[str], dict | str]] = {
    "analysis": lambda _: ANALYSIS,
    "quality": lambda _: QUALITY,
    "scenario": scenario_reply,
    "testcase": testcase_reply,
    "review": review_reply,
    "supplement": supplement_reply,
    "direct": direct_reply,
}


class FakeLLM:
    def __init__(self, handlers: dict[str, Callable[[str], dict | str]] | None = None, model: str = "fake-flash"):
        self.handlers = {**DEFAULT_HANDLERS, **(handlers or {})}
        self.model = model
        self.records: list[CallRecord] = []
        self.calls: list[tuple[str, list[dict]]] = []

    async def chat(self, messages, *, stage, json_mode=True, temperature=None):
        self.calls.append((stage, messages))
        text = "\n".join(m["content"] for m in messages if m["role"] == "user")
        reply = self.handlers[stage](text)
        content = reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
        return LLMResponse(text=content, model=self.model, prompt_tokens=len(text) // 2,
                           completion_tokens=len(content) // 2, latency_ms=1)

    async def list_models(self):
        return ["fake-flash", "fake-pro"]

    def stage_count(self, stage: str) -> int:
        return sum(1 for s, _ in self.calls if s == stage)
