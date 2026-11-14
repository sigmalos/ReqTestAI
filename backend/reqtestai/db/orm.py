"""数据库实体（选题报告图 5-3 / 表 5-1）。

project ─< requirement ─< requirement_issue
   │            └──< requirement_case >──┐
   ├─< test_case ────────────────────────┘
   ├─< test_scenario
   └─< llm_call
结构化需求的完整内容以 JSON 形式存储在 requirement.structured_data 中，便于元模型演化。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now() -> datetime:
    return datetime.now()


class Base(DeclarativeBase):
    pass


requirement_case = Table(
    "requirement_case",
    Base.metadata,
    Column("requirement_pk", ForeignKey("requirement.id", ondelete="CASCADE"), primary_key=True),
    Column("test_case_pk", ForeignKey("test_case.id", ondelete="CASCADE"), primary_key=True),
)


class Project(Base):
    __tablename__ = "project"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    raw_text: Mapped[str] = mapped_column(Text, default="")
    system_name: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(30), default="created")  # created/analyzed/generated
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    requirements: Mapped[list["RequirementRow"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="RequirementRow.id")
    test_cases: Mapped[list["TestCaseRow"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="TestCaseRow.id")
    issues: Mapped[list["IssueRow"]] = relationship(cascade="all, delete-orphan", order_by="IssueRow.id")
    scenarios: Mapped[list["ScenarioRow"]] = relationship(cascade="all, delete-orphan", order_by="ScenarioRow.id")
    llm_calls: Mapped[list["LLMCallRow"]] = relationship(cascade="all, delete-orphan")


class RequirementRow(Base):
    __tablename__ = "requirement"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    req_id: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(String(30))
    structured_data: Mapped[dict] = mapped_column(JSON)
    source_verified: Mapped[bool] = mapped_column(Boolean, default=True)
    # unconfirmed / confirmed / modified / rejected（rejected 不计入有效需求）
    confirm_status: Mapped[str] = mapped_column(String(20), default="unconfirmed")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    project: Mapped[Project] = relationship(back_populates="requirements")
    test_cases: Mapped[list["TestCaseRow"]] = relationship(secondary=requirement_case,
                                                           back_populates="requirements")


class IssueRow(Base):
    __tablename__ = "requirement_issue"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    issue_id: Mapped[str] = mapped_column(String(20))
    requirement_id: Mapped[str | None] = mapped_column(String(20), nullable=True)  # 需求编号
    type: Mapped[str] = mapped_column(String(30))
    severity: Mapped[str] = mapped_column(String(10), default="medium")
    description: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text, default="")
    clarification_questions: Mapped[list] = mapped_column(JSON, default=list)
    suggestion: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(10), default="llm")
    status: Mapped[str] = mapped_column(String(20), default="open")  # open/answered/resolved/ignored
    answer: Mapped[str] = mapped_column(Text, default="")


class ScenarioRow(Base):
    __tablename__ = "test_scenario"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    scenario_id: Mapped[str] = mapped_column(String(30))
    requirement_ids: Mapped[list] = mapped_column(JSON, default=list)
    type: Mapped[str] = mapped_column(String(30))
    design_method: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    data: Mapped[dict] = mapped_column(JSON)


class TestCaseRow(Base):
    __tablename__ = "test_case"
    __test__ = False

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(300))
    type: Mapped[str] = mapped_column(String(30))
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    scenario_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    preconditions: Mapped[list] = mapped_column(JSON, default=list)
    steps: Mapped[list] = mapped_column(JSON, default=list)
    test_data: Mapped[list] = mapped_column(JSON, default=list)
    expected_result: Mapped[str] = mapped_column(Text)
    certainty: Mapped[str] = mapped_column(String(20), default="confirmed")
    status: Mapped[str] = mapped_column(String(20), default="active")
    source: Mapped[str] = mapped_column(String(20), default="generated")
    duplicate_of: Mapped[str | None] = mapped_column(String(20), nullable=True)
    review_notes: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    round: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    project: Mapped[Project] = relationship(back_populates="test_cases")
    requirements: Mapped[list[RequirementRow]] = relationship(secondary=requirement_case,
                                                              back_populates="test_cases",
                                                              order_by="RequirementRow.id")


class LLMCallRow(Base):
    __tablename__ = "llm_call"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("project.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(100))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str] = mapped_column(Text, default="")
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
