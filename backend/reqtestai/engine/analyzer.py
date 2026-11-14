"""需求理解模块：自然语言需求 → 结构化需求模型。"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..llm import prompts
from ..llm.client import ChatModel
from ..llm.structured import generate_structured
from ..metamodel import RequirementModel
from .textsim import contained_in


@dataclass
class AnalysisResult:
    model: RequirementModel
    source_verified: dict[str, bool] = field(default_factory=dict)
    unresolved_errors: list[str] = field(default_factory=list)
    attempts: int = 1


def check_requirement_model(model: RequirementModel) -> list[str]:
    """语义校验：编号唯一、依赖引用有效。"""
    errors = []
    ids = [r.id for r in model.requirements]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        errors.append(f"需求编号重复：{', '.join(dup)}，请保证每条需求编号唯一")
    known = set(ids)
    for r in model.requirements:
        bad = [d for d in r.depends_on if d not in known or d == r.id]
        if bad:
            errors.append(f"{r.id} 的 depends_on 引用了不存在或自身的需求编号：{', '.join(bad)}")
    return errors


def renumber(model: RequirementModel) -> RequirementModel:
    """按原文顺序把需求重新编号为 REQ-001…，并同步更新依赖关系。"""
    mapping: dict[str, str] = {}
    for i, r in enumerate(model.requirements, 1):
        mapping.setdefault(r.id, f"REQ-{i:03d}")
    for i, r in enumerate(model.requirements, 1):
        r.id = f"REQ-{i:03d}"
        if not r.title.strip():
            r.title = r.description[:20]
        r.depends_on = sorted({mapping[d] for d in r.depends_on if d in mapping and mapping[d] != r.id})
    return model


def verify_sources(model: RequirementModel, raw_text: str) -> dict[str, bool]:
    """核验每条需求的 source_text 是否确实来自原文，作为可追踪性的依据。"""
    result = {}
    for r in model.requirements:
        src = r.source_text.strip()
        if src.startswith("澄清"):
            result[r.id] = True
        else:
            result[r.id] = bool(src) and contained_in(src, raw_text)
    return result


async def analyze_requirements(llm: ChatModel, raw_text: str, *, clarifications: list[dict] | None = None,
                               max_repair: int = 2) -> AnalysisResult:
    res = await generate_structured(
        llm, stage="analysis", messages=prompts.analysis_messages(raw_text, clarifications),
        schema=RequirementModel, check=check_requirement_model, max_repair=max_repair,
    )
    model = renumber(res.value)
    return AnalysisResult(model, verify_sources(model, raw_text), res.unresolved_errors, res.attempts)
