"""结构化需求元模型（Structured Requirement Metamodel）。

本模块是 ReqTestAI 的核心制品定义，对应选题报告第 4.2 节的类图：

    Project 1 ── * Requirement 1 ── * RequirementIssue
                        │ 1
                        └── * TestScenario 1 ── * TestCase
    Requirement * ── * TestCase      （多对多追踪关系）

需求中的每一项信息都标注确定性 Certainty，用以区分“原文明确 / 模型推断 / 待确认”。
LLM 的每个处理阶段都以这些模型作为输入输出契约，并通过 Pydantic 进行结构校验。

为提高 LLM 输出的一次通过率，部分字段在校验前做了宽松归一化（例如中文枚举别名、
字符串自动包装为条目），但必需字段与引用关系仍严格校验。
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# --------------------------------------------------------------------------- 枚举
class _AliasEnum(str, Enum):
    """支持中文别名与大小写宽松匹配的字符串枚举。"""

    @classmethod
    def _aliases(cls) -> dict[str, str]:
        return {}

    @classmethod
    def _missing_(cls, value: object):  # type: ignore[override]
        if not isinstance(value, str):
            return None
        key = value.strip().lower().replace("-", "_").replace(" ", "_")
        for member in cls:
            if member.value == key:
                return member
        alias = cls._aliases().get(value.strip()) or cls._aliases().get(key)
        if alias:
            return cls(alias)
        return None


class Certainty(_AliasEnum):
    """信息确定性：原文明确、模型推断、待确认。"""

    explicit = "explicit"
    inferred = "inferred"
    to_confirm = "to_confirm"

    @classmethod
    def _aliases(cls) -> dict[str, str]:
        return {
            "原文明确": "explicit", "明确": "explicit", "confirmed": "explicit", "certain": "explicit",
            "模型推断": "inferred", "推断": "inferred", "inference": "inferred", "implicit": "inferred",
            "待确认": "to_confirm", "unconfirmed": "to_confirm", "uncertain": "to_confirm",
            "pending": "to_confirm", "unknown": "to_confirm", "tbd": "to_confirm",
        }


class RequirementType(_AliasEnum):
    functional = "functional"
    business_rule = "business_rule"
    constraint = "constraint"
    non_functional = "non_functional"

    @classmethod
    def _aliases(cls) -> dict[str, str]:
        return {
            "功能需求": "functional", "功能": "functional", "function": "functional",
            "业务规则": "business_rule", "rule": "business_rule", "business": "business_rule",
            "约束": "constraint", "约束条件": "constraint", "constraints": "constraint",
            "非功能需求": "non_functional", "非功能": "non_functional", "nonfunctional": "non_functional",
            "performance": "non_functional", "security": "non_functional",
        }


class Priority(_AliasEnum):
    high = "high"
    medium = "medium"
    low = "low"

    @classmethod
    def _aliases(cls) -> dict[str, str]:
        return {"高": "high", "中": "medium", "低": "low", "p0": "high", "p1": "high", "p2": "medium",
                "p3": "low", "critical": "high", "normal": "medium"}


class DataType(_AliasEnum):
    string = "string"
    integer = "integer"
    number = "number"
    boolean = "boolean"
    date = "date"
    datetime = "datetime"
    enum = "enum"
    other = "other"

    @classmethod
    def _aliases(cls) -> dict[str, str]:
        return {"int": "integer", "整数": "integer", "float": "number", "decimal": "number",
                "数值": "number", "数字": "number", "金额": "number", "str": "string", "text": "string",
                "字符串": "string", "文本": "string", "bool": "boolean", "布尔": "boolean",
                "日期": "date", "时间": "datetime", "time": "datetime", "枚举": "enum", "object": "other",
                "array": "other", "list": "other"}


class IssueType(_AliasEnum):
    """需求质量问题类型，对应完整性、明确性、一致性、可测试性四个检查维度。"""

    incompleteness = "incompleteness"
    ambiguity = "ambiguity"
    inconsistency = "inconsistency"
    untestability = "untestability"

    @classmethod
    def _aliases(cls) -> dict[str, str]:
        return {
            "完整性": "incompleteness", "不完整": "incompleteness", "需求不完整": "incompleteness",
            "missing": "incompleteness", "incomplete": "incompleteness", "completeness": "incompleteness",
            "明确性": "ambiguity", "模糊": "ambiguity", "歧义": "ambiguity", "ambiguous": "ambiguity",
            "vague": "ambiguity", "clarity": "ambiguity",
            "一致性": "inconsistency", "冲突": "inconsistency", "逻辑冲突": "inconsistency",
            "conflict": "inconsistency", "consistency": "inconsistency",
            "可测试性": "untestability", "不可测试": "untestability", "testability": "untestability",
            "untestable": "untestability",
        }


class Severity(_AliasEnum):
    high = "high"
    medium = "medium"
    low = "low"

    @classmethod
    def _aliases(cls) -> dict[str, str]:
        return {"高": "high", "中": "medium", "低": "low", "critical": "high", "major": "high",
                "minor": "low"}


class ScenarioType(_AliasEnum):
    """测试场景五分类：正常、边界、异常、业务规则、多条件组合。"""

    normal = "normal"
    boundary = "boundary"
    exception = "exception"
    business_rule = "business_rule"
    combination = "combination"

    @classmethod
    def _aliases(cls) -> dict[str, str]:
        return {
            "正常": "normal", "正常场景": "normal", "正常测试": "normal", "positive": "normal",
            "happy_path": "normal", "functional": "normal",
            "边界": "boundary", "边界场景": "boundary", "边界测试": "boundary", "boundary_value": "boundary",
            "异常": "exception", "异常场景": "exception", "异常测试": "exception", "negative": "exception",
            "error": "exception", "abnormal": "exception", "invalid": "exception",
            "业务规则": "business_rule", "业务规则场景": "business_rule", "rule": "business_rule",
            "business": "business_rule",
            "组合": "combination", "组合场景": "combination", "多条件组合": "combination",
            "combinatorial": "combination", "combined": "combination",
        }


class DesignMethod(_AliasEnum):
    equivalence_partitioning = "equivalence_partitioning"
    boundary_value = "boundary_value"
    decision_table = "decision_table"
    state_transition = "state_transition"
    error_guessing = "error_guessing"
    scenario = "scenario"

    @classmethod
    def _aliases(cls) -> dict[str, str]:
        return {
            "等价类": "equivalence_partitioning", "等价类划分": "equivalence_partitioning",
            "equivalence": "equivalence_partitioning", "equivalence_class": "equivalence_partitioning",
            "边界值": "boundary_value", "边界值分析": "boundary_value", "boundary": "boundary_value",
            "boundary_value_analysis": "boundary_value",
            "决策表": "decision_table", "判定表": "decision_table", "因果图": "decision_table",
            "状态迁移": "state_transition", "状态转换": "state_transition", "state": "state_transition",
            "错误推测": "error_guessing", "错误推测法": "error_guessing", "error": "error_guessing",
            "场景法": "scenario", "场景": "scenario", "use_case": "scenario", "scenario_based": "scenario",
        }


class CaseCertainty(_AliasEnum):
    """测试用例预期结果的确定性：已由需求支持 / 待人工确认。"""

    confirmed = "confirmed"
    to_confirm = "to_confirm"

    @classmethod
    def _aliases(cls) -> dict[str, str]:
        return {"explicit": "confirmed", "明确": "confirmed", "确定": "confirmed", "supported": "confirmed",
                "待确认": "to_confirm", "待人工确认": "to_confirm", "inferred": "to_confirm",
                "uncertain": "to_confirm", "unconfirmed": "to_confirm"}


# --------------------------------------------------------------------------- 工具
def _as_list(value: Any) -> Any:
    if value is None or value == "":
        return []
    if isinstance(value, (str, dict)):
        return [value]
    return value


def _norm_req_id(value: str) -> str:
    """将 REQ1 / req-1 / R1 等写法统一为 REQ-001。"""
    m = re.search(r"(\d+)", str(value))
    if not m:
        return str(value).strip()
    return f"REQ-{int(m.group(1)):03d}"


def _alias_keys(data: Any, aliases: dict[str, tuple[str, ...]]) -> Any:
    """LLM 常用同义键名（如 name/test_name 代替 title）映射为规范字段名。"""
    if not isinstance(data, dict):
        return data
    data = dict(data)
    for field_name, candidates in aliases.items():
        if data.get(field_name) in (None, "", []):
            for c in candidates:
                if data.get(c) not in (None, "", []):
                    data[field_name] = data[c]
                    break
    return data


class _Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True, use_enum_values=False)


# --------------------------------------------------------------------------- 需求模型
class ModelItem(_Lenient):
    """带确定性标注的需求信息条目（前置条件、业务规则、约束等）。"""

    content: str = Field(min_length=1, description="条目内容")
    certainty: Certainty = Field(default=Certainty.explicit, description="explicit/inferred/to_confirm")

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, data: Any) -> Any:
        if isinstance(data, str):
            return {"content": data}
        if isinstance(data, dict) and "content" not in data:
            for key in ("text", "description", "value", "rule", "condition"):
                if key in data:
                    return {**data, "content": data[key]}
        return data


class InputField(_Lenient):
    """需求涉及的输入参数；数值型参数的 min/max 用于自动边界值分析。"""

    name: str = Field(min_length=1, description="参数名称，如“申请借阅数量”")
    data_type: DataType = Field(default=DataType.string)
    description: str = ""
    min_value: float | None = Field(default=None, description="允许的最小值（含）")
    max_value: float | None = Field(default=None, description="允许的最大值（含）")
    min_length: int | None = Field(default=None, description="字符串最小长度（含）")
    max_length: int | None = Field(default=None, description="字符串最大长度（含）")
    allowed_values: list[str] = Field(default_factory=list, description="枚举型参数的合法取值")
    required: bool = True
    certainty: Certainty = Certainty.explicit

    @field_validator("allowed_values", mode="before")
    @classmethod
    def _list(cls, v: Any) -> Any:
        return [str(x) for x in _as_list(v)]

    @field_validator("data_type", mode="before")
    @classmethod
    def _dtype(cls, v: Any) -> Any:
        if v is None:
            return DataType.string
        try:
            return DataType(v)
        except ValueError:
            return DataType.other

    @field_validator("min_value", "max_value", "min_length", "max_length", mode="before")
    @classmethod
    def _num(cls, v: Any) -> Any:
        if v in (None, "", "null", "无"):
            return None
        if isinstance(v, str):
            m = re.search(r"-?\d+(\.\d+)?", v)
            return float(m.group(0)) if m else None
        return v


class Requirement(_Lenient):
    """结构化需求条目——需求理解与测试生成之间的中间表示。"""

    @model_validator(mode="before")
    @classmethod
    def _keys(cls, data: Any) -> Any:
        return _alias_keys(data, {
            "id": ("requirement_id", "req_id"), "title": ("name", "summary"),
            "expected_behavior": ("outputs", "expected_result", "expected_results", "output"),
            "error_handling": ("exceptions", "exception_handling", "error_behavior"),
            "source_text": ("source", "original_text"),
        })

    id: str = Field(description="需求编号，格式 REQ-001")
    title: str = Field(default="", description="简短标题（不超过 20 字）")
    type: RequirementType = Field(default=RequirementType.functional)
    description: str = Field(min_length=1, description="需求描述")
    priority: Priority = Priority.medium
    actors: list[str] = Field(default_factory=list, description="参与者/角色")
    preconditions: list[ModelItem] = Field(default_factory=list, description="前置条件")
    inputs: list[InputField] = Field(default_factory=list, description="输入条件/参数")
    business_rules: list[ModelItem] = Field(default_factory=list, description="业务规则")
    constraints: list[ModelItem] = Field(default_factory=list, description="数量、时间、范围等约束")
    expected_behavior: list[ModelItem] = Field(default_factory=list, description="正常情况下的输出结果")
    error_handling: list[ModelItem] = Field(default_factory=list, description="失败/异常时的系统行为")
    source_text: str = Field(default="", description="对应的原始需求文本（逐字摘录）")
    depends_on: list[str] = Field(default_factory=list, description="依赖的其他需求编号")
    certainty: Certainty = Field(default=Certainty.explicit, description="该需求整体的确定性")
    open_questions: list[str] = Field(default_factory=list, description="分析时发现的待澄清问题")

    @field_validator(
        "preconditions", "business_rules", "constraints", "expected_behavior", "error_handling",
        "inputs", mode="before",
    )
    @classmethod
    def _items(cls, v: Any) -> Any:
        return _as_list(v)

    @field_validator("actors", "open_questions", mode="before")
    @classmethod
    def _strs(cls, v: Any) -> Any:
        return [str(x) for x in _as_list(v) if str(x).strip()]

    @field_validator("depends_on", mode="before")
    @classmethod
    def _deps(cls, v: Any) -> Any:
        return [_norm_req_id(x) for x in _as_list(v) if str(x).strip()]

    @field_validator("id", mode="before")
    @classmethod
    def _id(cls, v: Any) -> Any:
        return _norm_req_id(v) if v is not None else v

    # ---- 便捷属性（供测试设计方法与覆盖分析使用）
    def all_items(self) -> list[ModelItem]:
        return [*self.preconditions, *self.business_rules, *self.constraints,
                *self.expected_behavior, *self.error_handling]

    def condition_items(self) -> list[ModelItem]:
        return [*self.preconditions, *self.business_rules, *self.constraints]

    def summary(self) -> str:
        return f"{self.id} {self.title or self.description}"


class RequirementModel(_Lenient):
    """需求理解阶段的完整输出。"""

    system_name: str = Field(default="", description="被测系统名称")
    requirements: list[Requirement] = Field(min_length=1)
    glossary: list[str] = Field(default_factory=list, description="关键术语")

    @field_validator("glossary", mode="before")
    @classmethod
    def _gl(cls, v: Any) -> Any:
        out = []
        for x in _as_list(v):
            if isinstance(x, dict):
                x = "：".join(str(i) for i in x.values())
            out.append(str(x))
        return out


# --------------------------------------------------------------------------- 质量问题
class RequirementIssue(_Lenient):
    @model_validator(mode="before")
    @classmethod
    def _keys(cls, data: Any) -> Any:
        return _alias_keys(data, {
            "type": ("issue_type", "category"), "description": ("problem", "issue", "detail"),
            "clarification_questions": ("questions", "clarifications", "clarification_question"),
        })

    id: str = Field(default="", description="问题编号，如 ISS-001（系统自动分配）")
    requirement_id: str | None = Field(default=None, description="对应需求编号；全局问题可为空")
    type: IssueType
    severity: Severity = Severity.medium
    description: str = Field(min_length=1)
    evidence: str = Field(default="", description="触发该问题的原文或模型片段")
    clarification_questions: list[str] = Field(default_factory=list)
    suggestion: str = ""
    source: str = Field(default="llm", description="rule：规则检查；llm：模型检查")

    @field_validator("clarification_questions", mode="before")
    @classmethod
    def _qs(cls, v: Any) -> Any:
        return [str(x) for x in _as_list(v) if str(x).strip()]

    @field_validator("requirement_id", mode="before")
    @classmethod
    def _rid(cls, v: Any) -> Any:
        if v in (None, "", "null", "global", "全局"):
            return None
        if isinstance(v, list):
            v = v[0] if v else None
            if v is None:
                return None
        return _norm_req_id(v)


class QualityReport(_Lenient):
    issues: list[RequirementIssue] = Field(default_factory=list)


# --------------------------------------------------------------------------- 测试场景与用例
class TestScenario(_Lenient):
    __test__ = False  # 避免被 pytest 误识别为测试类

    id: str = Field(default="", description="场景编号（系统自动分配）")
    requirement_ids: list[str] = Field(min_length=1, description="关联需求编号")
    type: ScenarioType
    design_method: DesignMethod = DesignMethod.scenario
    title: str = Field(min_length=1)
    description: str = ""
    conditions: list[str] = Field(default_factory=list, description="场景的输入条件/状态")
    expected_outcome: str = Field(min_length=1, description="预期结果")
    basis: str = Field(default="", description="依据的需求条目内容")
    certainty: Certainty = Certainty.explicit

    @model_validator(mode="before")
    @classmethod
    def _keys(cls, data: Any) -> Any:
        return _alias_keys(data, {
            "title": ("name", "scenario_name", "scenario", "summary", "description"),
            "expected_outcome": ("expected_result", "expected", "expected_behavior", "outcome"),
            "requirement_ids": ("requirement_id", "related_requirements", "requirements"),
            "type": ("scenario_type", "category"),
            "conditions": ("input_conditions", "inputs", "preconditions"),
        })

    @field_validator("requirement_ids", mode="before")
    @classmethod
    def _rids(cls, v: Any) -> Any:
        return [_norm_req_id(x) for x in _as_list(v)]

    @field_validator("conditions", mode="before")
    @classmethod
    def _conds(cls, v: Any) -> Any:
        if isinstance(v, dict):
            return [f"{k}={val}" for k, val in v.items()]
        return [str(x) for x in _as_list(v)]

    @field_validator("design_method", mode="before")
    @classmethod
    def _dm(cls, v: Any) -> Any:
        try:
            return DesignMethod(v) if v else DesignMethod.scenario
        except ValueError:
            return DesignMethod.scenario


class ScenarioSet(_Lenient):
    scenarios: list[TestScenario] = Field(min_length=1)


class TestDataItem(_Lenient):
    __test__ = False

    name: str
    value: str

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, data: Any) -> Any:
        if isinstance(data, dict):
            name = data.get("name") or data.get("field") or data.get("key") or data.get("参数") or "数据"
            value = data.get("value", data.get("值", ""))
            return {"name": str(name), "value": str(value)}
        if isinstance(data, str):
            if "：" in data or ":" in data:
                k, _, val = re.split(r"([:：])", data, maxsplit=1)
                return {"name": k.strip(), "value": val.strip()}
            return {"name": "数据", "value": data}
        return data


class TestCase(_Lenient):
    """标准化测试用例。"""

    __test__ = False

    id: str = Field(default="", description="用例编号 TC-001（系统自动分配）")
    title: str = Field(min_length=1, description="测试名称")
    requirement_ids: list[str] = Field(min_length=1, description="关联需求编号")
    scenario_id: str | None = None
    type: ScenarioType = Field(description="测试类型")
    priority: Priority = Priority.medium
    preconditions: list[str] = Field(default_factory=list)
    steps: list[str] = Field(min_length=1)
    test_data: list[TestDataItem] = Field(default_factory=list)
    expected_result: str = Field(min_length=1)
    certainty: CaseCertainty = CaseCertainty.confirmed
    notes: str = ""

    @model_validator(mode="before")
    @classmethod
    def _keys(cls, data: Any) -> Any:
        return _alias_keys(data, {
            "title": ("name", "test_name", "case_name", "test_title", "summary"),
            "expected_result": ("expected", "expected_outcome", "expected_results", "result"),
            "requirement_ids": ("requirement_id", "related_requirements", "requirements"),
            "type": ("test_type", "scenario_type", "category"),
            "steps": ("test_steps", "procedure"),
            "test_data": ("input_data", "inputs", "data"),
            "id": ("case_id", "test_id"),
        })

    @field_validator("requirement_ids", mode="before")
    @classmethod
    def _rids(cls, v: Any) -> Any:
        return [_norm_req_id(x) for x in _as_list(v)]

    @field_validator("preconditions", "steps", mode="before")
    @classmethod
    def _strs(cls, v: Any) -> Any:
        return [str(x).strip() for x in _as_list(v) if str(x).strip()]

    @field_validator("test_data", mode="before")
    @classmethod
    def _data(cls, v: Any) -> Any:
        if isinstance(v, dict):
            return [{"name": k, "value": "" if val is None else str(val)} for k, val in v.items()]
        return _as_list(v)

    @field_validator("expected_result", mode="before")
    @classmethod
    def _exp(cls, v: Any) -> Any:
        if isinstance(v, list):
            return "；".join(str(x) for x in v)
        return v

    @field_validator("scenario_id", mode="before")
    @classmethod
    def _sid(cls, v: Any) -> Any:
        return str(v) if v not in (None, "") else None

    @field_validator("certainty", mode="before")
    @classmethod
    def _cert(cls, v: Any) -> Any:
        try:
            return CaseCertainty(v) if v else CaseCertainty.confirmed
        except ValueError:
            return CaseCertainty.to_confirm


class TestCaseSet(_Lenient):
    __test__ = False

    test_cases: list[TestCase] = Field(min_length=1)


class CaseReview(_Lenient):
    case_id: str
    consistent: bool = True
    certainty: CaseCertainty = CaseCertainty.confirmed
    problems: list[str] = Field(default_factory=list)

    @field_validator("problems", mode="before")
    @classmethod
    def _p(cls, v: Any) -> Any:
        return [str(x) for x in _as_list(v)]


class ReviewResult(_Lenient):
    """第三阶段：用例一致性检查与遗漏补充。"""

    reviews: list[CaseReview] = Field(default_factory=list)
    supplementary_cases: list[TestCase] = Field(default_factory=list)





# --------------------------------------------------------------------------- 运行期记录
class CaseStatus(_AliasEnum):
    active = "active"            # 有效
    duplicate = "duplicate"      # 相似度去重判定为重复
    needs_review = "needs_review"  # 校验未通过 / 关联需求变更，需人工复核
    invalid = "invalid"          # 人工判定无效


class TestCaseRecord(TestCase):
    """带生成来源与状态的测试用例（工具内部及持久化使用）。"""

    __test__ = False

    source: str = Field(default="generated", description="generated/review/supplement/direct/manual")
    status: CaseStatus = CaseStatus.active
    duplicate_of: str | None = None
    review_notes: list[str] = Field(default_factory=list)
    round: int = Field(default=0, description="覆盖反馈补充轮次，0 表示首轮生成")

    @property
    def is_valid(self) -> bool:
        return self.status in (CaseStatus.active, CaseStatus.needs_review)

__all__ = [name for name in globals() if not name.startswith("_")]
