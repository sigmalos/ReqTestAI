"""接口请求 / 响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..db.orm import IssueRow, Project, RequirementRow, ScenarioRow, TestCaseRow
from ..services import repository as repo


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    raw_text: str = ""


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    raw_text: str | None = None


class ProjectStats(BaseModel):
    requirements: int = 0
    open_issues: int = 0
    test_cases: int = 0
    scenarios: int = 0


class ProjectOut(BaseModel):
    id: int
    name: str
    description: str
    raw_text: str
    system_name: str
    status: str
    created_at: datetime
    updated_at: datetime
    clarifications: list[dict] = Field(default_factory=list)
    stats: ProjectStats

    @classmethod
    def of(cls, p: Project) -> "ProjectOut":
        return cls(
            id=p.id, name=p.name, description=p.description, raw_text=p.raw_text, system_name=p.system_name,
            status=p.status, created_at=p.created_at, updated_at=p.updated_at,
            clarifications=(p.options or {}).get("clarifications", []),
            stats=ProjectStats(requirements=len(p.requirements),
                               open_issues=sum(1 for i in p.issues if i.status == "open"),
                               test_cases=len(p.test_cases), scenarios=len(p.scenarios)),
        )


class AnalyzeRequest(BaseModel):
    project_id: int
    use_clarifications: bool = True
    options: dict[str, Any] | None = None


class RequirementOut(BaseModel):
    id: int
    req_id: str
    confirm_status: str
    source_verified: bool
    case_count: int
    data: dict[str, Any]

    @classmethod
    def of(cls, r: RequirementRow) -> "RequirementOut":
        return cls(id=r.id, req_id=r.req_id, confirm_status=r.confirm_status, source_verified=r.source_verified,
                   case_count=sum(1 for c in r.test_cases if c.status != "duplicate"),
                   data=repo.requirement_from_row(r).model_dump(mode="json"))


class RequirementCreate(BaseModel):
    project_id: int
    data: dict[str, Any]


class RequirementUpdate(BaseModel):
    data: dict[str, Any] | None = None
    confirm_status: Literal["unconfirmed", "confirmed", "modified", "rejected"] | None = None


class IssueOut(BaseModel):
    id: int
    issue_id: str
    requirement_id: str | None
    type: str
    severity: str
    description: str
    evidence: str
    clarification_questions: list[str]
    suggestion: str
    source: str
    status: str
    answer: str

    @classmethod
    def of(cls, i: IssueRow) -> "IssueOut":
        return cls(id=i.id, issue_id=i.issue_id, requirement_id=i.requirement_id, type=i.type, severity=i.severity,
                   description=i.description, evidence=i.evidence, clarification_questions=i.clarification_questions,
                   suggestion=i.suggestion, source=i.source, status=i.status, answer=i.answer)


class IssueUpdate(BaseModel):
    status: Literal["open", "answered", "resolved", "ignored"] | None = None
    answer: str | None = None


class GenerateRequest(BaseModel):
    project_id: int
    requirement_ids: list[str] | None = None
    options: dict[str, Any] | None = None


class SupplementRequest(BaseModel):
    options: dict[str, Any] | None = None


class ScenarioOut(BaseModel):
    id: int
    data: dict[str, Any]

    @classmethod
    def of(cls, s: ScenarioRow) -> "ScenarioOut":
        return cls(id=s.id, data=repo.scenario_from_row(s).model_dump(mode="json"))


class CaseOut(BaseModel):
    pk: int
    data: dict[str, Any]
    updated_at: datetime

    @classmethod
    def of(cls, row: TestCaseRow) -> "CaseOut":
        return cls(pk=row.id, data=repo.case_from_row(row).model_dump(mode="json"), updated_at=row.updated_at)


class CaseCreate(BaseModel):
    project_id: int
    data: dict[str, Any]


class CaseUpdate(BaseModel):
    data: dict[str, Any]


class ExportRequest(BaseModel):
    project_id: int
    format: Literal["md", "csv", "xlsx", "json"] = "md"


class SettingsUpdate(BaseModel):
    model: str | None = None
    thinking: bool | None = None
    max_repair_attempts: int | None = Field(default=None, ge=0, le=5)
    coverage_max_rounds: int | None = Field(default=None, ge=0, le=5)
