"""需求质量检查模块：规则检查 + LLM 检查，覆盖完整性 / 明确性 / 一致性 / 可测试性四个维度。"""

from __future__ import annotations

import re
from collections import defaultdict

from ..llm import prompts
from ..llm.client import ChatModel
from ..llm.structured import generate_structured
from ..metamodel import (
    Certainty,
    IssueType,
    QualityReport,
    RequirementIssue,
    RequirementModel,
    RequirementType,
    Severity,
)
from .textsim import jaccard

VAGUE_WORDS = [
    "尽快", "及时", "快速", "迅速", "适当", "适量", "合理", "较多", "较少", "大量", "少量", "一些", "若干",
    "一般", "通常", "友好", "方便", "简单", "灵活", "高效", "稳定", "等等", "左右", "大约",
    "必要时", "视情况", "足够", "良好",
]
_VAGUE_RE = re.compile("|".join(map(re.escape, VAGUE_WORDS)))
_NUMERIC_RULE = re.compile(r"(最多|至多|不超过|最少|至少|不少于)([一-龥]{0,6}?)(\d+(?:\.\d+)?)\s*([一-龥a-zA-Z%]?)")


def rule_check(model: RequirementModel) -> list[RequirementIssue]:
    """基于元模型字段的确定性检查（不调用 LLM）。"""
    issues: list[RequirementIssue] = []
    numeric_rules: dict[tuple[str, str, str], set[tuple[str, str]]] = defaultdict(set)
    no_error_handling: list[str] = []

    for r in model.requirements:
        # 明确性：模糊词语
        texts = [r.source_text, r.description, *(i.content for i in r.all_items())]
        words = sorted({w for t in texts for w in _VAGUE_RE.findall(t or "")})
        if words:
            issues.append(RequirementIssue(
                requirement_id=r.id, type=IssueType.ambiguity, severity=Severity.medium, source="rule",
                description=f"需求中存在模糊词语：{'、'.join(words)}，难以确定可判定的预期结果",
                evidence=r.source_text or r.description,
                clarification_questions=[f"“{w}”的具体标准是什么（给出明确的数值、时限或范围）？" for w in words[:3]],
            ))
        # 完整性：待确认条目与分析阶段的开放问题
        pending = [i.content for i in r.all_items() if i.certainty == Certainty.to_confirm]
        pending += [f.name for f in r.inputs if f.certainty == Certainty.to_confirm]
        if pending or r.open_questions:
            qs = list(r.open_questions) + [f"请确认：{p}" for p in pending]
            issues.append(RequirementIssue(
                requirement_id=r.id, type=IssueType.incompleteness, source="rule",
                severity=Severity.high if len(qs) > 2 else Severity.medium,
                description="需求存在待确认或缺失的信息：" + "；".join(pending or r.open_questions)[:200],
                evidence=r.source_text, clarification_questions=qs[:4],
            ))
        # 可测试性：缺少预期结果 / 缺少失败处理
        if not r.expected_behavior and r.type != RequirementType.non_functional:
            issues.append(RequirementIssue(
                requirement_id=r.id, type=IssueType.untestability, severity=Severity.high, source="rule",
                description="需求未说明执行后的预期结果，无法确定测试判定依据", evidence=r.source_text,
                clarification_questions=["该功能执行成功后系统应呈现什么结果？"],
            ))
        elif r.condition_items() and not r.error_handling and r.type != RequirementType.non_functional:
            no_error_handling.append(r.id)
        # 收集数值约束，用于一致性检查
        for t in [r.description, *(i.content for i in r.condition_items())]:
            for m in _NUMERIC_RULE.finditer(t):
                key = (m.group(1), m.group(2), m.group(4))
                numeric_rules[key].add((m.group(3), r.id))

    # 可测试性：失败时的系统反馈缺失属于普遍现象，汇总为一条全局问题，避免逐条重复报告
    if no_error_handling:
        issues.append(RequirementIssue(
            requirement_id=None, type=IssueType.untestability, severity=Severity.low, source="rule",
            description=f"{len(no_error_handling)} 条带约束的需求未说明条件不满足时系统的返回结果或提示信息："
                        + "、".join(no_error_handling),
            clarification_questions=["当条件不满足时，系统应统一如何反馈（错误提示文案、错误码、是否允许重试）？"],
        ))

    # 一致性：同一约束出现不同数值
    for (verb, subject, unit), values in numeric_rules.items():
        nums = {v for v, _ in values}
        if len(nums) > 1 and subject:
            rids = sorted({rid for _, rid in values})
            issues.append(RequirementIssue(
                requirement_id=rids[0], type=IssueType.inconsistency, severity=Severity.high, source="rule",
                description=f"“{verb}{subject}”在 {', '.join(rids)} 中给出了不同的数值："
                            f"{'、'.join(sorted(nums))}{unit}",
                evidence="；".join(f"{rid}: {verb}{subject}{v}{unit}" for v, rid in sorted(values)),
                clarification_questions=[f"“{verb}{subject}”的正确取值是多少？"],
            ))
    return issues


def check_issue_refs(known: set[str]):
    def _check(report: QualityReport) -> list[str]:
        bad = sorted({i.requirement_id for i in report.issues if i.requirement_id and i.requirement_id not in known})
        return [f"requirement_id 引用了不存在的需求编号：{', '.join(bad)}；可用编号：{', '.join(sorted(known))}"] if bad else []
    return _check


async def llm_check(llm: ChatModel, raw_text: str, model: RequirementModel,
                    max_repair: int = 2) -> list[RequirementIssue]:
    known = {r.id for r in model.requirements}
    res = await generate_structured(
        llm, stage="quality", messages=prompts.quality_messages(raw_text, model), schema=QualityReport,
        check=check_issue_refs(known), max_repair=max_repair,
    )
    issues = []
    for i in res.value.issues:
        if i.requirement_id and i.requirement_id not in known:
            i.requirement_id = None
        i.source = "llm"
        issues.append(i)
    return issues


def _issue_text(i: RequirementIssue) -> str:
    return i.description + " " + " ".join(i.clarification_questions)


def merge_issues(rule_issues: list[RequirementIssue], llm_issues: list[RequirementIssue]) -> list[RequirementIssue]:
    """合并规则与 LLM 的检查结果并去重；被合并的规则问题把澄清问题并入 LLM 问题。"""
    merged: list[RequirementIssue] = []
    for li in llm_issues:  # LLM 自身的重复
        if any(m.requirement_id == li.requirement_id and m.type == li.type
               and jaccard(_issue_text(m), _issue_text(li)) >= 0.5 for m in merged):
            continue
        merged.append(li)
    for ri in rule_issues:
        target = None
        for li in merged:
            if li.requirement_id != ri.requirement_id or li.type != ri.type:
                continue
            same_word = ri.type == IssueType.ambiguity and any(
                w in li.description + li.evidence for w in _VAGUE_RE.findall(ri.description))
            # 规则检查的“待确认/开放问题”与 LLM 对同一需求的完整性问题通常是同一回事，直接合并
            if (same_word or ri.type in (IssueType.untestability, IssueType.incompleteness)
                    or jaccard(_issue_text(li), _issue_text(ri)) >= 0.25):
                target = li
                break
        if target is None:
            merged.append(ri)
        else:
            for q in ri.clarification_questions:
                if all(jaccard(q, x) < 0.5 for x in target.clarification_questions):
                    target.clarification_questions.append(q)
    order = {"high": 0, "medium": 1, "low": 2}
    merged.sort(key=lambda i: (i.requirement_id or "ZZZ", order[i.severity.value]))
    for n, issue in enumerate(merged, 1):
        issue.id = f"ISS-{n:03d}"
    return merged


async def check_quality(llm: ChatModel | None, raw_text: str, model: RequirementModel, *,
                        use_llm: bool = True, max_repair: int = 2) -> list[RequirementIssue]:
    rules = rule_check(model)
    llm_issues = await llm_check(llm, raw_text, model, max_repair) if (use_llm and llm is not None) else []
    return merge_issues(rules, llm_issues)
