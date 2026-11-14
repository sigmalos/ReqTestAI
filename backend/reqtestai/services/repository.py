"""ORM 行与元模型对象之间的转换及持久化操作。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.orm import IssueRow, LLMCallRow, Project, RequirementRow, ScenarioRow, TestCaseRow
from ..llm.client import CallRecord
from ..metamodel import Requirement, RequirementIssue, TestCaseRecord, TestScenario


class NotFound(LookupError):
    pass


def get_project(db: Session, project_id: int) -> Project:
    p = db.get(Project, project_id)
    if p is None:
        raise NotFound(f"项目 {project_id} 不存在")
    return p


# --------------------------------------------------------------------------- 需求
def requirement_from_row(row: RequirementRow) -> Requirement:
    return Requirement.model_validate({**row.structured_data, "id": row.req_id})


def active_requirements(project: Project) -> list[Requirement]:
    """有效需求（排除被用户标记为 rejected 的需求）。"""
    return [requirement_from_row(r) for r in project.requirements if r.confirm_status != "rejected"]


def requirement_row_from_model(project_id: int, req: Requirement, verified: bool = True) -> RequirementRow:
    return RequirementRow(
        project_id=project_id, req_id=req.id, title=req.title, description=req.description,
        type=req.type.value, structured_data=req.model_dump(mode="json"), source_verified=verified,
    )


def apply_requirement(row: RequirementRow, req: Requirement) -> None:
    row.title, row.description, row.type = req.title, req.description, req.type.value
    row.structured_data = req.model_dump(mode="json")


def clear_analysis(db: Session, project: Project) -> None:
    """重新分析时清空需求及其下游制品（场景、用例、问题），保证编号体系一致。"""
    for coll in (project.test_cases, project.scenarios, project.issues, project.requirements):
        for row in list(coll):
            db.delete(row)
    db.flush()
    db.expire(project)


def next_requirement_no(project: Project) -> int:
    nums = [int(r.req_id.split("-")[-1]) for r in project.requirements if r.req_id.split("-")[-1].isdigit()]
    return max(nums, default=0) + 1


# --------------------------------------------------------------------------- 问题
def issue_row(project_id: int, issue: RequirementIssue) -> IssueRow:
    return IssueRow(
        project_id=project_id, issue_id=issue.id, requirement_id=issue.requirement_id, type=issue.type.value,
        severity=issue.severity.value, description=issue.description, evidence=issue.evidence,
        clarification_questions=issue.clarification_questions, suggestion=issue.suggestion, source=issue.source,
    )


def issue_from_row(row: IssueRow) -> RequirementIssue:
    return RequirementIssue(
        id=row.issue_id, requirement_id=row.requirement_id, type=row.type, severity=row.severity,
        description=row.description, evidence=row.evidence, clarification_questions=row.clarification_questions,
        suggestion=row.suggestion, source=row.source,
    )


# --------------------------------------------------------------------------- 场景
def scenario_row(project_id: int, sc: TestScenario) -> ScenarioRow:
    return ScenarioRow(project_id=project_id, scenario_id=sc.id, requirement_ids=sc.requirement_ids,
                       type=sc.type.value, design_method=sc.design_method.value, title=sc.title,
                       data=sc.model_dump(mode="json"))


def scenario_from_row(row: ScenarioRow) -> TestScenario:
    return TestScenario.model_validate({**row.data, "id": row.scenario_id})


# --------------------------------------------------------------------------- 用例
def case_from_row(row: TestCaseRow) -> TestCaseRecord:
    return TestCaseRecord.model_validate({
        "id": row.case_id, "title": row.title, "requirement_ids": [r.req_id for r in row.requirements] or ["REQ-000"],
        "scenario_id": row.scenario_id, "type": row.type, "priority": row.priority,
        "preconditions": row.preconditions, "steps": row.steps or ["（无）"], "test_data": row.test_data,
        "expected_result": row.expected_result or "（无）", "certainty": row.certainty, "notes": row.notes,
        "source": row.source, "status": row.status, "duplicate_of": row.duplicate_of,
        "review_notes": row.review_notes, "round": row.round,
    })


def apply_case(db: Session, project: Project, row: TestCaseRow, case: TestCaseRecord) -> None:
    row.title, row.type, row.priority = case.title, case.type.value, case.priority.value
    row.scenario_id = case.scenario_id
    row.preconditions, row.steps = case.preconditions, case.steps
    row.test_data = [d.model_dump() for d in case.test_data]
    row.expected_result, row.certainty, row.notes = case.expected_result, case.certainty.value, case.notes
    row.status, row.source, row.duplicate_of = case.status.value, case.source, case.duplicate_of
    row.review_notes, row.round = case.review_notes, case.round
    by_id = {r.req_id: r for r in project.requirements}
    row.requirements = [by_id[rid] for rid in dict.fromkeys(case.requirement_ids) if rid in by_id]


def add_cases(db: Session, project: Project, cases: list[TestCaseRecord]) -> list[TestCaseRow]:
    rows = []
    for c in cases:
        row = TestCaseRow(project_id=project.id, case_id=c.id, title=c.title, type=c.type.value,
                          expected_result=c.expected_result)
        apply_case(db, project, row, c)
        db.add(row)
        rows.append(row)
    db.flush()
    return rows


def next_case_no(project: Project) -> int:
    nums = [int(c.case_id.split("-")[-1]) for c in project.test_cases if c.case_id.split("-")[-1].isdigit()]
    return max(nums, default=0) + 1


def find_case(db: Session, case_pk: int) -> TestCaseRow:
    row = db.get(TestCaseRow, case_pk)
    if row is None:
        raise NotFound(f"测试用例 {case_pk} 不存在")
    return row


def find_requirement(db: Session, req_pk: int) -> RequirementRow:
    row = db.get(RequirementRow, req_pk)
    if row is None:
        raise NotFound(f"需求 {req_pk} 不存在")
    return row


def project_cases(db: Session, project_id: int) -> list[TestCaseRow]:
    return list(db.scalars(select(TestCaseRow).where(TestCaseRow.project_id == project_id)
                           .order_by(TestCaseRow.id)))


# --------------------------------------------------------------------------- LLM 调用日志
def save_llm_calls(db: Session, project_id: int, records: list[CallRecord]) -> None:
    for r in records:
        db.add(LLMCallRow(project_id=project_id, stage=r.stage, model=r.model, prompt_tokens=r.prompt_tokens,
                          completion_tokens=r.completion_tokens, latency_ms=r.latency_ms, attempts=r.attempts,
                          success=r.success, error=r.error[:2000]))
