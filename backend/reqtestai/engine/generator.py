"""测试场景与测试用例生成模块（三阶段 Prompt 策略）。

阶段一：结构化需求 + 设计建议 → 测试场景
阶段二：测试场景 → 标准化测试用例
阶段三：用例与需求模型的一致性检查 + 遗漏补充
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..llm import prompts
from ..llm.client import ChatModel
from ..llm.structured import generate_structured
from ..metamodel import (
    CaseCertainty,
    CaseStatus,
    Certainty,
    Requirement,
    RequirementIssue,
    ReviewResult,
    ScenarioSet,
    TestCase,
    TestCaseRecord,
    TestCaseSet,
    TestScenario,
)
from .design_methods import design_hints


@dataclass
class RequirementGeneration:
    requirement_id: str
    scenarios: list[TestScenario] = field(default_factory=list)
    cases: list[TestCaseRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _ref_check(known: set[str], attr: str):
    def _check(value) -> list[str]:
        items = getattr(value, attr)
        bad = sorted({rid for it in items for rid in it.requirement_ids if rid not in known})
        if bad:
            return [f"requirement_ids 中存在无效的需求编号：{', '.join(bad)}；可用编号：{', '.join(sorted(known))}"]
        return []
    return _check


def _req_num(req_id: str) -> str:
    return req_id.split("-")[-1]


def to_record(case: TestCase, *, source: str, round_no: int = 0) -> TestCaseRecord:
    return TestCaseRecord(**case.model_dump(), source=source, round=round_no)


async def generate_scenarios(llm: ChatModel, req: Requirement, all_reqs: list[Requirement],
                             issues: list[RequirementIssue] | None, max_repair: int = 2) -> list[TestScenario]:
    known = {r.id for r in all_reqs}
    context = [f"- {r.id} {r.description}" for r in all_reqs if r.id != req.id]
    res = await generate_structured(
        llm, stage="scenario",
        messages=prompts.scenario_messages(req, context, design_hints(req), issues),
        schema=ScenarioSet, check=_ref_check(known, "scenarios"), max_repair=max_repair,
    )
    scenarios = []
    for k, sc in enumerate(res.value.scenarios, 1):
        sc.requirement_ids = [r for r in dict.fromkeys(sc.requirement_ids) if r in known] or [req.id]
        if req.id not in sc.requirement_ids:
            sc.requirement_ids.insert(0, req.id)
        sc.id = f"SC-{_req_num(req.id)}-{k:02d}"
        scenarios.append(sc)
    return scenarios


async def generate_cases(llm: ChatModel, req: Requirement, scenarios: list[TestScenario],
                         known: set[str], max_repair: int = 2) -> tuple[list[TestCaseRecord], list[str]]:
    sc_ids = {s.id for s in scenarios}
    sc_by_id = {s.id: s for s in scenarios}

    def check(value: TestCaseSet) -> list[str]:
        errors = _ref_check(known, "test_cases")(value)
        covered = {c.scenario_id for c in value.test_cases}
        missing = sorted(sc_ids - covered)
        if missing:
            errors.append(f"以下测试场景没有对应的测试用例：{', '.join(missing)}")
        return errors

    res = await generate_structured(
        llm, stage="testcase", messages=prompts.testcase_messages(req, scenarios),
        schema=TestCaseSet, check=check, max_repair=max_repair,
    )
    cases = []
    for c in res.value.test_cases:
        c.requirement_ids = [r for r in dict.fromkeys(c.requirement_ids) if r in known] or [req.id]
        if c.scenario_id not in sc_ids:
            c.scenario_id = None
        sc = sc_by_id.get(c.scenario_id or "")
        if sc is not None and sc.certainty == Certainty.to_confirm:
            c.certainty = CaseCertainty.to_confirm  # 场景预期待确认时，用例同样待确认
        cases.append(to_record(c, source="generated"))
    return cases, res.unresolved_errors


async def review_cases(llm: ChatModel, req: Requirement, cases: list[TestCaseRecord], known: set[str],
                       max_repair: int = 2) -> list[TestCaseRecord]:
    """阶段三：一致性检查，返回补充的用例；对原用例原地标注审查结论。"""
    local = {f"C{i}": c for i, c in enumerate(cases, 1)}
    view = [c.model_copy(update={"id": k}) for k, c in local.items()]

    def check(value: ReviewResult) -> list[str]:
        errors = _ref_check(known, "supplementary_cases")(value)
        bad = sorted({r.case_id for r in value.reviews if r.case_id not in local})
        if bad:
            errors.append(f"reviews 中的 case_id 不存在：{', '.join(bad)}；可用：{', '.join(local)}")
        return errors

    res = await generate_structured(
        llm, stage="review", messages=prompts.review_messages(req, [TestCase(**v.model_dump()) for v in view]),
        schema=ReviewResult, check=check, max_repair=max_repair,
    )
    for rv in res.value.reviews:
        case = local.get(rv.case_id)
        if case is None:
            continue
        if rv.certainty == CaseCertainty.to_confirm:
            case.certainty = CaseCertainty.to_confirm
        if not rv.consistent:
            case.review_notes.extend(rv.problems or ["与需求模型不一致"])
            case.status = CaseStatus.needs_review
    extra = []
    for c in res.value.supplementary_cases:
        c.requirement_ids = [r for r in c.requirement_ids if r in known] or [req.id]
        c.scenario_id = None
        extra.append(to_record(c, source="review"))
    return extra


async def generate_for_requirement(llm: ChatModel, req: Requirement, all_reqs: list[Requirement], *,
                                   issues: list[RequirementIssue] | None = None, use_review: bool = True,
                                   max_repair: int = 2) -> RequirementGeneration:
    known = {r.id for r in all_reqs}
    out = RequirementGeneration(req.id)
    out.scenarios = await generate_scenarios(llm, req, all_reqs, issues, max_repair)
    cases, unresolved = await generate_cases(llm, req, out.scenarios, known, max_repair)
    if unresolved:
        out.warnings.extend(f"{req.id} 用例生成：{e}" for e in unresolved)
    if use_review and cases:
        try:
            cases += await review_cases(llm, req, cases, known, max_repair)
        except Exception as exc:  # 审查失败不影响主流程
            out.warnings.append(f"{req.id} 一致性检查失败：{exc}")
    out.cases = cases
    return out


async def supplement_cases(llm: ChatModel, req: Requirement, missing_types: list[str], existing_titles: list[str],
                           known: set[str], round_no: int, max_repair: int = 2) -> list[TestCaseRecord]:
    res = await generate_structured(
        llm, stage="supplement", messages=prompts.supplement_messages(req, missing_types, existing_titles),
        schema=TestCaseSet, check=_ref_check(known, "test_cases"), max_repair=max_repair,
    )
    out = []
    for c in res.value.test_cases:
        c.requirement_ids = [r for r in c.requirement_ids if r in known] or [req.id]
        c.scenario_id = None
        out.append(to_record(c, source="supplement", round_no=round_no))
    return out


async def generate_direct(llm: ChatModel, raw_text: str, max_repair: int = 2) -> list[TestCaseRecord]:
    """基线方法：原始需求直接生成测试用例（不做结构化建模）。"""
    res = await generate_structured(llm, stage="direct", messages=prompts.direct_messages(raw_text),
                                    schema=TestCaseSet, max_repair=max_repair)
    return [to_record(c, source="direct") for c in res.value.test_cases]


def assign_case_ids(cases: list[TestCaseRecord], start: int = 1) -> int:
    n = start
    for c in cases:
        c.id = f"TC-{n:03d}"
        n += 1
    return n
