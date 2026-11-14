"""实验评估（选题报告第 7 章）：以人工编制的参考需求 / 参考问题为统一口径，由裁判模型判定。

评价指标（表 7-3）：
- 需求提取准确率   = 正确提取的参考需求数 / 参考需求总数
- 问题识别准确率   = 正确识别的问题数 / 系统识别的问题数（另给出与人工标注问题的匹配召回率）
- 测试用例有效率   = 判定有效的用例数 / 生成用例总数
- 需求覆盖率       = 被至少一条有效用例覆盖的参考需求数 / 参考需求总数
- 测试点覆盖率     = 被有效用例覆盖的参考测试点数 / 参考测试点总数（细化 RQ3，衡量边界/异常场景）
- 重复用例率       = 重复用例数 / 生成用例总数（各组统一使用同一去重算法）
- 测试设计耗时、LLM 调用次数与 token 消耗

裁判模型可通过 JUDGE_MODEL_NAME 指定为与生成模型不同的模型，以降低“自评偏好”。
人工评审时可导出 judgments 字段逐条复核。
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from pydantic import BaseModel, Field, field_validator

from .engine.dedup import mark_duplicates
from .llm.client import ChatModel
from .llm.structured import generate_structured
from .metamodel import RequirementIssue, RequirementModel, TestCaseRecord

CASE_BATCH = 15


# --------------------------------------------------------------------------- 裁判输出模型
class _ExtractionMatch(BaseModel):
    reference_id: str
    matched_ids: list[str] = Field(default_factory=list)
    correct: bool
    reason: str = ""


class ExtractionJudgement(BaseModel):
    matches: list[_ExtractionMatch]


class _IssueVerdict(BaseModel):
    issue_id: str
    matched_reference: str | None = None
    valid: bool
    reason: str = ""

    @field_validator("matched_reference", mode="before")
    @classmethod
    def _none(cls, v: Any) -> Any:
        return None if v in ("", "null", "none", "None", []) else (v[0] if isinstance(v, list) else v)


class IssueJudgement(BaseModel):
    judgments: list[_IssueVerdict]


class _CaseVerdict(BaseModel):
    case_id: str
    valid: bool
    reason: str = ""
    requirement_ids: list[str] = Field(default_factory=list)
    test_points: list[str] = Field(default_factory=list)


class CaseJudgement(BaseModel):
    judgments: list[_CaseVerdict]


SYSTEM = {"role": "system", "content": "你是一名严格、客观的软件测试评审专家，负责评估自动化工具的输出质量。"
                                       "只输出一个合法的 JSON 对象。"}


def _refs_text(reference: dict, with_points: bool) -> str:
    lines = []
    for r in reference["reference_requirements"]:
        lines.append(f"{r['id']}：{r['description']}")
        if with_points:
            lines += [f"    {p['id']}（{p['type']}）：{p['description']}" for p in r["test_points"]]
    return "\n".join(lines)


# --------------------------------------------------------------------------- 三类裁判
async def judge_extraction(judge: ChatModel, raw_text: str, reference: dict, model: RequirementModel) -> ExtractionJudgement:
    extracted = [{"id": r.id, "description": r.description,
                  "conditions": [i.content for i in r.condition_items()],
                  "expected": [i.content for i in r.expected_behavior]} for r in model.requirements]
    prompt = f"""请评估需求抽取结果。对每条参考需求，判断抽取结果中是否存在与之对应的需求条目（可以是一条或多条），
并判断其语义与关键约束（数值、条件、对象）是否被正确提取、没有被歪曲（correct）。
没有对应条目或关键约束错误/缺失时 correct=false。

原始需求：
{raw_text}

参考需求：
{_refs_text(reference, False)}

工具抽取的结构化需求：
{json.dumps(extracted, ensure_ascii=False)}

输出格式：{{"matches":[{{"reference_id":"R1","matched_ids":["REQ-001"],"correct":true,"reason":"..."}}]}}
必须覆盖全部 {len(reference['reference_requirements'])} 条参考需求。"""
    ids = {r["id"] for r in reference["reference_requirements"]}

    def check(v: ExtractionJudgement) -> list[str]:
        missing = ids - {m.reference_id for m in v.matches}
        return [f"缺少对参考需求 {', '.join(sorted(missing))} 的判定"] if missing else []

    res = await generate_structured(judge, stage="judge_extraction", schema=ExtractionJudgement, check=check,
                                    messages=[SYSTEM, {"role": "user", "content": prompt}], temperature=0)
    return res.value


async def judge_issues(judge: ChatModel, raw_text: str, reference: dict,
                       issues: list[RequirementIssue], model: RequirementModel | None) -> IssueJudgement:
    if not issues:
        return IssueJudgement(judgments=[])
    req_desc = {r.id: r.description for r in (model.requirements if model else [])}
    items = [{"issue_id": i.id, "requirement": req_desc.get(i.requirement_id or "", "全局"), "type": i.type.value,
              "description": i.description} for i in issues]
    refs = "\n".join(f"{x['id']}（{x['requirement_id']}，{x['type']}）：{x['description']}"
                     for x in reference["reference_issues"])
    prompt = f"""请评估工具识别出的需求质量问题。对每个问题判断：
- matched_reference：与哪条人工标注的参考问题实质相同（没有则为 null）；
- valid：该问题是否为原始需求中真实存在、且会影响测试设计的问题（与参考问题匹配的一定为 true；
  未被参考问题列出但确实成立的也为 true；把原文已明确说明的内容当作问题、或纯属吹毛求疵的为 false）。

原始需求：
{raw_text}

参考需求：
{_refs_text(reference, False)}

人工标注的参考问题：
{refs}

工具识别的问题：
{json.dumps(items, ensure_ascii=False)}

输出格式：{{"judgments":[{{"issue_id":"ISS-001","matched_reference":"I1","valid":true,"reason":"..."}}]}}"""
    ids = {i.id for i in issues}

    def check(v: IssueJudgement) -> list[str]:
        missing = ids - {j.issue_id for j in v.judgments}
        return [f"缺少对问题 {', '.join(sorted(missing))} 的判定"] if missing else []

    res = await generate_structured(judge, stage="judge_issues", schema=IssueJudgement, check=check,
                                    messages=[SYSTEM, {"role": "user", "content": prompt}], temperature=0)
    return res.value


async def _judge_case_batch(judge: ChatModel, raw_text: str, reference: dict,
                            cases: list[TestCaseRecord]) -> list[_CaseVerdict]:
    view = [{"case_id": c.id, "title": c.title, "preconditions": c.preconditions, "steps": c.steps,
             "test_data": {d.name: d.value for d in c.test_data}, "expected_result": c.expected_result,
             "marked_to_confirm": c.certainty.value == "to_confirm"} for c in cases]
    prompt = f"""请逐条评审测试用例，判断：
1. valid：用例是否有效。有效需同时满足：
   (a) 与原始需求不矛盾，验证的是原始需求中的功能或规则；
   (b) 步骤可执行、输入数据明确；
   (c) 预期结果可判定，并且能从原始需求得到支持；若原始需求确实未规定该行为，用例已标记为待确认
       （marked_to_confirm=true 或预期结果写明“待确认”）也视为有效；
   (d) 没有把原始需求未规定的具体业务规则（如凭空捏造的金额、次数、提示文案）当作确定的预期结果。
2. requirement_ids：该用例验证的参考需求编号（可多个；与任何参考需求无关则为空）；
3. test_points：该用例实际覆盖到的参考测试点编号（输入条件与预期结论都要对应上才算覆盖）。

原始需求：
{raw_text}

参考需求与测试点：
{_refs_text(reference, True)}

待评审的测试用例：
{json.dumps(view, ensure_ascii=False)}

输出格式：{{"judgments":[{{"case_id":"TC-001","valid":true,"reason":"简要理由","requirement_ids":["R1"],"test_points":["R1-P1"]}}]}}
必须覆盖全部 {len(cases)} 条用例。"""
    ids = {c.id for c in cases}

    def check(v: CaseJudgement) -> list[str]:
        missing = ids - {j.case_id for j in v.judgments}
        return [f"缺少对用例 {', '.join(sorted(missing))} 的判定"] if missing else []

    res = await generate_structured(judge, stage="judge_cases", schema=CaseJudgement, check=check,
                                    messages=[SYSTEM, {"role": "user", "content": prompt}], temperature=0)
    return [j for j in res.value.judgments if j.case_id in ids]


async def judge_cases(judge: ChatModel, raw_text: str, reference: dict,
                      cases: list[TestCaseRecord]) -> list[_CaseVerdict]:
    batches = [cases[i : i + CASE_BATCH] for i in range(0, len(cases), CASE_BATCH)]
    results = await asyncio.gather(*(_judge_case_batch(judge, raw_text, reference, b) for b in batches))
    return [v for batch in results for v in batch]


# --------------------------------------------------------------------------- 指标汇总
def _ratio(a: float, b: float) -> float | None:
    return round(a / b * 100, 2) if b else None


async def evaluate_run(judge: ChatModel, raw_text: str, reference: dict, *, cases: list[TestCaseRecord],
                       model: RequirementModel | None = None, issues: list[RequirementIssue] | None = None,
                       seconds: float | None = None, llm_stats: dict | None = None) -> dict:
    cases = [c.model_copy(deep=True) for c in cases]
    for n, c in enumerate(cases, 1):  # 人工组的用例可能没有编号
        c.id = c.id or f"TC-{n:03d}"
    mark_duplicates(cases)  # 统一的去重口径
    ref_reqs = reference["reference_requirements"]
    all_points = {p["id"] for r in ref_reqs for p in r["test_points"]}

    tasks: dict[str, Any] = {"cases": judge_cases(judge, raw_text, reference, cases) if cases else None}
    if model is not None:
        tasks["extraction"] = judge_extraction(judge, raw_text, reference, model)
    if issues:
        tasks["issues"] = judge_issues(judge, raw_text, reference, issues, model)
    keys = [k for k, v in tasks.items() if v is not None]
    values = await asyncio.gather(*(tasks[k] for k in keys))
    out = dict(zip(keys, values, strict=True))

    metrics: dict[str, Any] = {"total_cases": len(cases)}
    verdicts: list[_CaseVerdict] = out.get("cases", [])
    valid = [v for v in verdicts if v.valid]
    covered_reqs = {r for v in valid for r in v.requirement_ids} & {r["id"] for r in ref_reqs}
    covered_points = {p for v in valid for p in v.test_points} & all_points
    metrics.update(
        valid_cases=len(valid),
        case_validity=_ratio(len(valid), len(cases)),
        requirement_coverage=_ratio(len(covered_reqs), len(ref_reqs)),
        test_point_coverage=_ratio(len(covered_points), len(all_points)),
        duplicate_rate=_ratio(sum(1 for c in cases if c.status.value == "duplicate"), len(cases)),
        to_confirm_rate=_ratio(sum(1 for c in cases if c.certainty.value == "to_confirm"), len(cases)),
        uncovered_reference_requirements=sorted({r["id"] for r in ref_reqs} - covered_reqs),
        uncovered_test_points=sorted(all_points - covered_points),
    )
    # 各类型测试点的覆盖率（边界 / 异常等）
    by_type: dict[str, list[str]] = {}
    for r in ref_reqs:
        for p in r["test_points"]:
            by_type.setdefault(p["type"], []).append(p["id"])
    metrics["test_point_coverage_by_type"] = {t: _ratio(len(set(ids) & covered_points), len(ids))
                                              for t, ids in by_type.items()}

    if "extraction" in out:
        ex: ExtractionJudgement = out["extraction"]
        metrics["extraction_accuracy"] = _ratio(sum(1 for m in ex.matches if m.correct), len(ref_reqs))
        metrics["extracted_requirements"] = len(model.requirements) if model else 0
    if issues is not None:
        ij: IssueJudgement | None = out.get("issues")
        js = ij.judgments if ij else []
        matched_refs = {j.matched_reference for j in js if j.matched_reference}
        metrics.update(
            identified_issues=len(issues),
            issue_precision=_ratio(sum(1 for j in js if j.valid), len(issues)),
            issue_precision_strict=_ratio(sum(1 for j in js if j.matched_reference), len(issues)),
            issue_recall=_ratio(len(matched_refs & {x["id"] for x in reference["reference_issues"]}),
                                len(reference["reference_issues"])),
        )
    if seconds is not None:
        metrics["design_seconds"] = round(seconds, 1)
    if llm_stats:
        metrics.update({f"llm_{k}": v for k, v in llm_stats.items()})

    return {
        "metrics": metrics,
        "judgments": {
            "cases": [v.model_dump() for v in verdicts],
            "extraction": out["extraction"].model_dump() if "extraction" in out else None,
            "issues": out["issues"].model_dump() if "issues" in out else None,
        },
    }
