"""测试覆盖分析模块。

需求条目覆盖率（式 3-1）：Coverage = N_covered / N_total × 100%
其中 N_covered 为至少关联一条有效测试用例的需求数量，N_total 为有效需求总数。
在此基础上进一步统计“场景类型覆盖率”：每条需求依据其模型字段推导出应具备的场景类型，
统计已被用例覆盖的比例，用于发现“有用例但边界/异常分支未覆盖”的部分覆盖需求。
"""

from __future__ import annotations

from collections import Counter

from pydantic import BaseModel, Field

from ..metamodel import CaseCertainty, Requirement, ScenarioType, TestCaseRecord
from .design_methods import expected_scenario_types


class RequirementCoverage(BaseModel):
    requirement_id: str
    title: str
    case_ids: list[str] = Field(default_factory=list)
    covered_types: list[str] = Field(default_factory=list)
    expected_types: list[str] = Field(default_factory=list)
    missing_types: list[str] = Field(default_factory=list)
    status: str  # full / partial / uncovered


class CoverageReport(BaseModel):
    total_requirements: int
    covered_requirements: int
    fully_covered_requirements: int
    uncovered_requirements: list[str]
    partial_requirements: list[str]
    coverage_rate: float               # 需求条目覆盖率（%）
    type_coverage_rate: float          # 场景类型覆盖率（%）
    total_cases: int
    valid_cases: int
    duplicate_cases: int
    to_confirm_cases: int
    type_distribution: dict[str, int]
    source_distribution: dict[str, int]
    items: list[RequirementCoverage]


def analyze_coverage(requirements: list[Requirement], cases: list[TestCaseRecord]) -> CoverageReport:
    valid = [c for c in cases if c.is_valid]
    items: list[RequirementCoverage] = []
    exp_total = exp_hit = 0
    for r in requirements:
        linked = [c for c in valid if r.id in c.requirement_ids]
        covered = sorted({c.type.value for c in linked})
        expected = [t.value for t in expected_scenario_types(r)]
        missing = [t for t in expected if t not in covered]
        exp_total += len(expected)
        exp_hit += len(expected) - len(missing)
        status = "uncovered" if not linked else ("partial" if missing else "full")
        items.append(RequirementCoverage(
            requirement_id=r.id, title=r.title or r.description[:30], case_ids=[c.id for c in linked],
            covered_types=covered, expected_types=expected, missing_types=missing, status=status,
        ))
    total = len(requirements)
    covered_n = sum(1 for i in items if i.status != "uncovered")
    return CoverageReport(
        total_requirements=total,
        covered_requirements=covered_n,
        fully_covered_requirements=sum(1 for i in items if i.status == "full"),
        uncovered_requirements=[i.requirement_id for i in items if i.status == "uncovered"],
        partial_requirements=[i.requirement_id for i in items if i.status == "partial"],
        coverage_rate=round(covered_n / total * 100, 2) if total else 0.0,
        type_coverage_rate=round(exp_hit / exp_total * 100, 2) if exp_total else 0.0,
        total_cases=len(cases),
        valid_cases=len(valid),
        duplicate_cases=sum(1 for c in cases if c.status.value == "duplicate"),
        to_confirm_cases=sum(1 for c in valid if c.certainty == CaseCertainty.to_confirm),
        type_distribution={t.value: n for t in ScenarioType
                           if (n := Counter(c.type for c in valid).get(t, 0))},
        source_distribution=dict(Counter(c.source for c in valid)),
        items=items,
    )
