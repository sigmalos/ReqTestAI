"""面向 Web 的交互式工作流：分析 → （用户澄清/确认）→ 生成 → 覆盖分析 → 补充。

LLM 调用期间不持有数据库会话：先读取所需数据，调用结束后再在新会话中持久化。
"""

from __future__ import annotations

import time

from sqlalchemy.orm import Session

from ..db.session import session_scope
from ..engine.analyzer import analyze_requirements
from ..engine.coverage import CoverageReport, analyze_coverage
from ..engine.dedup import mark_duplicates
from ..engine.pipeline import PipelineOptions, run_coverage_feedback, run_generation
from ..engine.quality import check_quality
from ..metamodel import TestCaseRecord
from . import repository as repo
from .jobs import Progress
from .runtime import current_settings, make_llm


def collect_clarifications(project) -> list[dict]:
    """历史澄清记录 + 本次已答复的问题。"""
    clar = list((project.options or {}).get("clarifications", []))
    seen = {c["question"] for c in clar}
    for issue in project.issues:
        if issue.status == "answered" and issue.answer.strip():
            q = issue.description
            if issue.clarification_questions:
                q += "（" + "；".join(issue.clarification_questions) + "）"
            if q not in seen:
                clar.append({"question": q, "answer": issue.answer.strip(), "requirement_id": issue.requirement_id})
                seen.add(q)
    return clar


def _options(overrides: dict | None) -> PipelineOptions:
    rt = current_settings()
    base = PipelineOptions(max_repair=rt.max_repair_attempts, max_feedback_rounds=rt.coverage_max_rounds)
    return base.model_copy(update=overrides or {})


async def analyze_project(project_id: int, progress: Progress, *, use_clarifications: bool = True,
                          options: dict | None = None) -> dict:
    opts = _options(options)
    with session_scope() as db:
        project = repo.get_project(db, project_id)
        raw = project.raw_text
        clar = collect_clarifications(project) if use_clarifications else []
    if not raw.strip():
        raise ValueError("项目尚未输入需求文本")
    llm = make_llm()
    t0 = time.perf_counter()
    progress(5, "LLM 需求理解与结构化建模" + (f"（含 {len(clar)} 条澄清）" if clar else ""))
    result = await analyze_requirements(llm, raw, clarifications=clar or None, max_repair=opts.max_repair)
    reqs = result.model.requirements
    progress(55, f"已抽取 {len(reqs)} 条结构化需求，开始质量检查")
    issues = await check_quality(llm, raw, result.model, use_llm=opts.use_quality_check, max_repair=opts.max_repair)
    progress(90, f"质量检查发现 {len(issues)} 个问题，正在保存")

    with session_scope() as db:
        project = repo.get_project(db, project_id)
        repo.clear_analysis(db, project)
        for r in reqs:
            db.add(repo.requirement_row_from_model(project.id, r, result.source_verified.get(r.id, True)))
        for i in issues:
            db.add(repo.issue_row(project.id, i))
        project.system_name = result.model.system_name or project.system_name
        project.status = "analyzed"
        project.options = {**(project.options or {}), "clarifications": clar,
                           "glossary": result.model.glossary}
        repo.save_llm_calls(db, project.id, llm.records)
    progress(100, f"分析完成：{len(reqs)} 条结构化需求，{len(issues)} 个需求问题")
    return {"requirements": len(reqs), "issues": len(issues), "clarifications": len(clar),
            "warnings": result.unresolved_errors, "seconds": round(time.perf_counter() - t0, 2)}


def _dedup_project(db: Session, project) -> int:
    rows = repo.project_cases(db, project.id)
    records = [repo.case_from_row(r) for r in rows]
    n = mark_duplicates(records)
    for row, rec in zip(rows, records, strict=True):
        row.status, row.duplicate_of = rec.status.value, rec.duplicate_of
    return n


async def generate_project(project_id: int, progress: Progress, *, requirement_ids: list[str] | None = None,
                           options: dict | None = None) -> dict:
    """生成测试场景与用例。requirement_ids 为空时全量重新生成（保留手工用例），否则只重新生成指定需求。"""
    opts = _options(options)
    with session_scope() as db:
        project = repo.get_project(db, project_id)
        reqs = repo.active_requirements(project)
        open_issues = [repo.issue_from_row(i) for i in project.issues if i.status == "open"]
    if not reqs:
        raise ValueError("项目还没有有效的结构化需求，请先执行需求分析")
    target_ids = set(requirement_ids or [r.id for r in reqs])
    targets = [r for r in reqs if r.id in target_ids]

    with session_scope() as db:  # 删除将被替换的旧制品
        project = repo.get_project(db, project_id)
        for row in list(project.test_cases):
            linked = {r.req_id for r in row.requirements}
            if row.source != "manual" and (not linked or linked <= target_ids):
                db.delete(row)
        for sc in list(project.scenarios):
            if set(sc.requirement_ids[:1]) <= target_ids:
                db.delete(sc)
        db.flush()
        db.expire(project)
        start_no = repo.next_case_no(project)
        existing = [repo.case_from_row(r) for r in project.test_cases]

    llm = make_llm()
    t0 = time.perf_counter()
    scenarios, cases, warnings = await run_generation(
        llm, reqs, open_issues, opts, progress, start_no=start_no, pct_range=(5, 75), targets=targets)
    added: list[TestCaseRecord] = []
    rounds = 0
    if opts.use_coverage_feedback:
        added, rounds, warns = await run_coverage_feedback(llm, reqs, existing + cases, opts, progress,
                                                           pct_range=(75, 95))
        warnings += warns

    with session_scope() as db:
        project = repo.get_project(db, project_id)
        for sc in scenarios:
            db.add(repo.scenario_row(project.id, sc))
        repo.add_cases(db, project, cases + added)
        dups = _dedup_project(db, project)
        project.status = "generated"
        repo.save_llm_calls(db, project.id, llm.records)
    progress(99, f"生成完成：{len(scenarios)} 个场景、{len(cases) + len(added)} 条用例，去重标记 {dups} 条")
    return {"scenarios": len(scenarios), "cases": len(cases), "supplemented": len(added),
            "feedback_rounds": rounds, "duplicates": dups, "warnings": warnings,
            "seconds": round(time.perf_counter() - t0, 2)}


async def supplement_project(project_id: int, progress: Progress, *, options: dict | None = None) -> dict:
    """覆盖反馈：仅针对未覆盖 / 部分覆盖的需求补充测试用例。"""
    opts = _options({**(options or {}), "use_coverage_feedback": True})
    with session_scope() as db:
        project = repo.get_project(db, project_id)
        reqs = repo.active_requirements(project)
        cases = [repo.case_from_row(r) for r in project.test_cases]
    if not reqs:
        raise ValueError("项目还没有有效的结构化需求")
    llm = make_llm()
    progress(5, "计算覆盖情况并补充测试用例")
    added, rounds, warnings = await run_coverage_feedback(llm, reqs, cases, opts, progress, pct_range=(5, 95))
    with session_scope() as db:
        project = repo.get_project(db, project_id)
        repo.add_cases(db, project, added)
        dups = _dedup_project(db, project)
        repo.save_llm_calls(db, project.id, llm.records)
    progress(100, f"补充完成：{rounds} 轮反馈，新增 {len(added)} 条用例")
    return {"supplemented": len(added), "feedback_rounds": rounds, "duplicates": dups, "warnings": warnings}


def project_coverage(db: Session, project_id: int) -> CoverageReport:
    project = repo.get_project(db, project_id)
    return analyze_coverage(repo.active_requirements(project),
                            [repo.case_from_row(r) for r in project.test_cases])


def mark_impacted_cases(db: Session, req_row) -> int:
    """需求变更影响分析：把关联该需求的用例标记为待复核。"""
    n = 0
    for case in req_row.test_cases:
        if case.status == "active":
            case.status = "needs_review"
            notes = list(case.review_notes or [])
            notes.append(f"关联需求 {req_row.req_id} 已修改，请复核")
            case.review_notes = notes
            n += 1
    return n
