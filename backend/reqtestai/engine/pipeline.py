"""分阶段处理流水线：

需求理解 → 结构化建模 → 质量检查 → 场景生成 → 用例生成 → 一致性检查 → 去重 → 覆盖分析 → 测试补充

``PipelineOptions`` 中的开关对应消融实验的各个版本：
    完整版本 = 结构化 + 歧义检测 + 覆盖反馈
    版本一   = 无结构化（直接生成）
    版本二   = 仅结构化
    版本三   = 结构化 + 歧义检测
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable

from pydantic import BaseModel, Field

from ..llm.client import CallRecord, ChatModel
from ..metamodel import Requirement, RequirementIssue, RequirementModel, TestCaseRecord, TestScenario
from .analyzer import analyze_requirements
from .coverage import CoverageReport, analyze_coverage
from .dedup import mark_duplicates
from .design_methods import TYPE_LABEL
from .generator import assign_case_ids, generate_direct, generate_for_requirement, supplement_cases
from .quality import check_quality

ProgressFn = Callable[[float, str], Awaitable[None] | None]


class PipelineOptions(BaseModel):
    use_structuring: bool = Field(True, description="是否先构建结构化需求模型")
    use_quality_check: bool = Field(True, description="是否进行需求歧义/质量检查")
    use_review: bool = Field(True, description="是否执行第三阶段一致性检查")
    use_coverage_feedback: bool = Field(True, description="是否根据覆盖分析补充用例")
    max_feedback_rounds: int = Field(2, ge=0, le=5)
    max_repair: int = Field(2, ge=0, le=5, description="结构化输出反馈修正次数上限 k")
    fill_partial: bool = Field(True, description="覆盖反馈是否也补充“部分覆盖”需求缺少的场景类型")


ABLATION_PRESETS: dict[str, PipelineOptions] = {
    "full": PipelineOptions(),
    "v1_direct": PipelineOptions(use_structuring=False, use_quality_check=False, use_review=False,
                                 use_coverage_feedback=False),
    "v2_structured": PipelineOptions(use_quality_check=False, use_coverage_feedback=False),
    "v3_structured_quality": PipelineOptions(use_coverage_feedback=False),
}


class PipelineResult(BaseModel):
    options: PipelineOptions
    requirement_model: RequirementModel | None = None
    source_verified: dict[str, bool] = Field(default_factory=dict)
    issues: list[RequirementIssue] = Field(default_factory=list)
    scenarios: list[TestScenario] = Field(default_factory=list)
    test_cases: list[TestCaseRecord] = Field(default_factory=list)
    coverage: CoverageReport | None = None
    feedback_rounds: int = 0
    warnings: list[str] = Field(default_factory=list)
    timings: dict[str, float] = Field(default_factory=dict)
    total_seconds: float = 0.0
    llm_calls: list[dict] = Field(default_factory=list)


async def _emit(progress: ProgressFn | None, pct: float, msg: str) -> None:
    if progress is None:
        return
    r = progress(pct, msg)
    if asyncio.iscoroutine(r):
        await r


async def run_generation(
    llm: ChatModel, requirements: list[Requirement], issues: list[RequirementIssue], opts: PipelineOptions,
    progress: ProgressFn | None = None, *, start_no: int = 1, pct_range: tuple[float, float] = (35, 85),
    targets: list[Requirement] | None = None,
) -> tuple[list[TestScenario], list[TestCaseRecord], list[str]]:
    """为 targets（默认全部需求）生成场景与用例；requirements 作为上下文与引用校验集合。"""
    targets = targets if targets is not None else requirements
    by_req: dict[str, list[RequirementIssue]] = defaultdict(list)
    for i in issues:
        if i.requirement_id:
            by_req[i.requirement_id].append(i)
    lo, hi = pct_range
    done = 0

    async def one(req: Requirement):
        nonlocal done
        g = await generate_for_requirement(
            llm, req, requirements, issues=by_req.get(req.id) if opts.use_quality_check else None,
            use_review=opts.use_review, max_repair=opts.max_repair,
        )
        done += 1
        await _emit(progress, lo + (hi - lo) * done / len(targets),
                    f"{req.id} 已生成 {len(g.scenarios)} 个场景、{len(g.cases)} 条用例（{done}/{len(targets)}）")
        return g

    await _emit(progress, lo, f"开始为 {len(targets)} 条需求生成测试场景与用例")
    results = await asyncio.gather(*(one(r) for r in targets), return_exceptions=True)
    scenarios, cases, warnings = [], [], []
    for req, g in zip(targets, results, strict=True):
        if isinstance(g, BaseException):
            warnings.append(f"{req.id} 生成失败：{g}")
            continue
        scenarios += g.scenarios
        cases += g.cases
        warnings += g.warnings
    assign_case_ids(cases, start_no)
    return scenarios, cases, warnings


async def run_coverage_feedback(
    llm: ChatModel, requirements: list[Requirement], cases: list[TestCaseRecord], opts: PipelineOptions,
    progress: ProgressFn | None = None, *, pct_range: tuple[float, float] = (85, 98),
) -> tuple[list[TestCaseRecord], int, list[str]]:
    """覆盖反馈回路：对未覆盖 / 部分覆盖的需求补充测试用例，直到全部覆盖或达到轮数上限。"""
    known = {r.id for r in requirements}
    by_id = {r.id: r for r in requirements}
    added: list[TestCaseRecord] = []
    warnings: list[str] = []
    rounds = 0
    next_no = max((int(c.id.split("-")[-1]) for c in cases if c.id.startswith("TC-")), default=0) + 1
    lo, hi = pct_range
    for rnd in range(1, opts.max_feedback_rounds + 1):
        report = analyze_coverage(requirements, cases + added)
        targets = [i for i in report.items if i.status == "uncovered" or (opts.fill_partial and i.status == "partial")]
        if not targets:
            break
        rounds = rnd
        await _emit(progress, lo + (hi - lo) * (rnd - 1) / opts.max_feedback_rounds,
                    f"第 {rnd} 轮覆盖反馈：{len(targets)} 条需求待补充 "
                    f"（未覆盖 {len(report.uncovered_requirements)}，部分覆盖 {len(report.partial_requirements)}）")

        async def one(item, pool=cases + added, round_no=rnd):
            missing = item.missing_types if item.case_ids else item.expected_types
            titles = [c.title for c in pool if item.requirement_id in c.requirement_ids]
            return await supplement_cases(llm, by_id[item.requirement_id],
                                          [f"{t}({TYPE_LABEL.get(t, t)})" for t in missing],
                                          titles, known, round_no, opts.max_repair)

        results = await asyncio.gather(*(one(t) for t in targets), return_exceptions=True)
        new: list[TestCaseRecord] = []
        for item, res in zip(targets, results, strict=True):
            if isinstance(res, BaseException):
                warnings.append(f"{item.requirement_id} 补充生成失败：{res}")
            else:
                new += res
        if not new:
            break
        next_no = assign_case_ids(new, next_no)
        added += new
        mark_duplicates(cases + added)
    return added, rounds, warnings


async def run_pipeline(llm: ChatModel, raw_text: str, opts: PipelineOptions | None = None,
                       progress: ProgressFn | None = None) -> PipelineResult:
    """非交互式的端到端流水线（实验与命令行使用）。"""
    opts = opts or PipelineOptions()
    result = PipelineResult(options=opts)
    t0 = time.perf_counter()
    first_record = len(llm.records)

    def lap(stage: str, start: float) -> None:
        result.timings[stage] = round(time.perf_counter() - start, 2)

    if not opts.use_structuring:
        s = time.perf_counter()
        await _emit(progress, 10, "直接生成测试用例（不经过结构化建模）")
        result.test_cases = await generate_direct(llm, raw_text, opts.max_repair)
        assign_case_ids(result.test_cases)
        mark_duplicates(result.test_cases)
        lap("direct_generation", s)
    else:
        s = time.perf_counter()
        await _emit(progress, 5, "LLM 需求理解与结构化建模")
        analysis = await analyze_requirements(llm, raw_text, max_repair=opts.max_repair)
        result.requirement_model = analysis.model
        result.source_verified = analysis.source_verified
        result.warnings += [f"需求模型：{e}" for e in analysis.unresolved_errors]
        lap("analysis", s)
        reqs = analysis.model.requirements
        await _emit(progress, 25, f"已抽取 {len(reqs)} 条结构化需求")

        s = time.perf_counter()
        result.issues = await check_quality(llm if opts.use_quality_check else None, raw_text, analysis.model,
                                            use_llm=opts.use_quality_check, max_repair=opts.max_repair)
        if not opts.use_quality_check:
            result.issues = []
        lap("quality_check", s)
        await _emit(progress, 35, f"质量检查发现 {len(result.issues)} 个问题")

        s = time.perf_counter()
        result.scenarios, result.test_cases, warns = await run_generation(llm, reqs, result.issues, opts, progress)
        result.warnings += warns
        mark_duplicates(result.test_cases)
        lap("generation", s)

        if opts.use_coverage_feedback:
            s = time.perf_counter()
            added, rounds, warns = await run_coverage_feedback(llm, reqs, result.test_cases, opts, progress)
            result.test_cases += added
            result.feedback_rounds = rounds
            result.warnings += warns
            lap("coverage_feedback", s)
        result.coverage = analyze_coverage(reqs, result.test_cases)

    result.total_seconds = round(time.perf_counter() - t0, 2)
    result.llm_calls = [r.__dict__ for r in llm.records[first_record:]]
    await _emit(progress, 100, "完成")
    return result


def summarize_calls(records: list[CallRecord] | list[dict]) -> dict:
    rows = [r if isinstance(r, dict) else r.__dict__ for r in records]
    return {
        "calls": len(rows),
        "attempts": sum(r["attempts"] for r in rows),
        "failed": sum(1 for r in rows if not r["success"]),
        "prompt_tokens": sum(r["prompt_tokens"] for r in rows),
        "completion_tokens": sum(r["completion_tokens"] for r in rows),
        "latency_s": round(sum(r["latency_ms"] for r in rows) / 1000, 2),
    }
