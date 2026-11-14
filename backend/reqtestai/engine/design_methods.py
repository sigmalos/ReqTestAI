"""由结构化需求模型确定性地推导测试设计建议（选题报告图 4-3）。

    需求模型字段             测试设计方法          场景类型
    inputs.min/max、数值约束 → 边界值分析        → boundary
    inputs.allowed_values    → 等价类划分        → normal / exception
    preconditions            → 等价类/错误推测   → exception
    business_rules           → 决策表            → business_rule
    多个条件                 → 决策表            → combination

这一步不依赖 LLM，体现“由模型驱动后续制品生成”：同一需求模型总能得到相同的设计建议，
LLM 只负责把这些建议落实为具体的测试场景。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..metamodel import DataType, Requirement, RequirementType, ScenarioType

_NUM = r"(\d+(?:\.\d+)?)"
_UNIT = r"\s*([本个位次天人元件张条项小时分钟秒岁字符MBGKBmb%]*)"
_GAP = r"\s*(?:[一-龥]{0,6}?)\s*"  # 允许“最多借阅 5 本”这类动词与数字之间的少量汉字

_MAX_PAT = re.compile(r"(最多|至多|不超过|不得超过|不能超过|不多于|不大于|不高于|上限为?|最高|最大|≤|<=)" + _GAP + _NUM + _UNIT)
_MIN_PAT = re.compile(r"(至少|最少|不少于|不低于|不小于|下限为?|最低|最小|≥|>=)" + _GAP + _NUM + _UNIT)
_RANGE_PAT = re.compile(_NUM + r"\s*(?:[-~～到至]|—)\s*" + _NUM + _UNIT)
_THRESH_PAT = re.compile(r"(超过|大于|多于|高于|少于|小于|低于|满|>|<)" + _GAP + _NUM + _UNIT)


@dataclass(frozen=True)
class NumericBound:
    subject: str           # 参数名或约束文本
    kind: str              # max / min / range / threshold
    low: float | None
    high: float | None
    unit: str = ""
    integer: bool = True


@dataclass(frozen=True)
class BoundaryPoint:
    subject: str
    value: str
    expectation: str       # 有效 / 无效 / 临界（需结合规则判断）


def _fmt(v: float, integer: bool) -> str:
    return str(int(v)) if integer else f"{v:g}"


def extract_bounds(req: Requirement) -> list[NumericBound]:
    bounds: list[NumericBound] = []
    for f in req.inputs:
        if f.min_value is not None or f.max_value is not None:
            kind = "range" if f.min_value is not None and f.max_value is not None else (
                "max" if f.max_value is not None else "min")
            bounds.append(NumericBound(f.name, kind, f.min_value, f.max_value, "",
                                       f.data_type != DataType.number))
        if f.min_length is not None or f.max_length is not None:
            kind = "range" if f.min_length is not None and f.max_length is not None else (
                "max" if f.max_length is not None else "min")
            bounds.append(NumericBound(f"{f.name}长度", kind, f.min_length, f.max_length, "字符", True))

    texts = [i.content for i in req.condition_items()] + [req.description]
    seen = {(b.low, b.high) for b in bounds}
    for text in texts:
        for pat, kind in ((_RANGE_PAT, "range"), (_MAX_PAT, "max"), (_MIN_PAT, "min"), (_THRESH_PAT, "threshold")):
            for m in pat.finditer(text):
                if kind == "range":
                    low, high, unit = float(m.group(1)), float(m.group(2)), m.group(3)
                    if low >= high:
                        continue
                else:
                    low = high = None
                    val, unit = float(m.group(2)), m.group(3)
                    if kind == "max":
                        high = val
                    elif kind == "min":
                        low = val
                    else:
                        low = high = val
                key = (low, high)
                if key in seen:
                    continue
                seen.add(key)
                integer = all(v is None or float(v).is_integer() for v in (low, high))
                bounds.append(NumericBound(text, kind, low, high, unit, integer))
    return bounds


def boundary_points(bound: NumericBound) -> list[BoundaryPoint]:
    step = 1.0 if bound.integer else 0.01
    s, u = bound.subject, bound.unit
    pts: list[tuple[float, str]] = []
    if bound.kind == "max" and bound.high is not None:
        h = bound.high
        if h > 1:
            pts.append((0, "有效（最小合法取值）"))
        pts += [(h - step, "有效"), (h, "有效（上边界）"), (h + step, "超出上限，应被拒绝")]
    elif bound.kind == "min" and bound.low is not None:
        lo = bound.low
        pts += [(lo - step, "低于下限，应被拒绝"), (lo, "有效（下边界）"), (lo + step, "有效")]
    elif bound.kind == "range" and bound.low is not None and bound.high is not None:
        lo, h = bound.low, bound.high
        pts += [(lo - step, "低于下限，应被拒绝"), (lo, "有效（下边界）"), (lo + step, "有效"),
                (h - step, "有效"), (h, "有效（上边界）"), (h + step, "超出上限，应被拒绝")]
    elif bound.kind == "threshold" and bound.low is not None:
        t = bound.low
        pts += [(t - step, "临界点以下"), (t, "临界点"), (t + step, "临界点以上")]
    out, seen = [], set()
    for v, e in pts:
        if v < 0 or v in seen:
            continue
        seen.add(v)
        out.append(BoundaryPoint(s, _fmt(v, bound.integer) + u, e))
    return out


def decision_table(req: Requirement, max_conditions: int = 6) -> list[list[str]] | None:
    """约简决策表：全部条件满足 + 每次仅一个条件不满足（n+1 条规则）。"""
    conds = [i.content for i in [*req.preconditions, *req.business_rules]][:max_conditions]
    if len(conds) < 2:
        return None
    rows = [["全部满足：" + "；".join(conds), "执行成功（正常流程）"]]
    for i, c in enumerate(conds):
        rows.append([f"仅不满足 C{i + 1}：{c}", "应被拒绝或给出相应提示"])
    return rows


def equivalence_classes(req: Requirement) -> list[str]:
    out = []
    for f in req.inputs:
        if f.allowed_values:
            out.append(f"{f.name}：有效等价类 {{{', '.join(f.allowed_values)}}}；无效等价类：不在上述取值中的值")
        elif f.data_type == DataType.boolean:
            out.append(f"{f.name}：true / false")
        if f.required:
            out.append(f"{f.name}：为空/未提供（无效等价类，只需一个场景；若该参数由系统计算而非用户输入则忽略）")
    return out


def has_numeric_constraint(req: Requirement) -> bool:
    return bool(extract_bounds(req))


def expected_scenario_types(req: Requirement) -> list[ScenarioType]:
    """覆盖分析时，依据需求模型字段推导该需求“应当”具备的场景类型。"""
    types = [ScenarioType.normal]
    if req.type == RequirementType.non_functional:
        return types
    if has_numeric_constraint(req):
        types.append(ScenarioType.boundary)
    if req.preconditions or req.inputs or req.error_handling:
        types.append(ScenarioType.exception)
    if req.business_rules or req.type == RequirementType.business_rule:
        types.append(ScenarioType.business_rule)
    if len(req.preconditions) + len(req.business_rules) >= 2 or len(req.condition_items()) >= 3:
        types.append(ScenarioType.combination)
    return types


TYPE_LABEL = {
    ScenarioType.normal: "正常", ScenarioType.boundary: "边界", ScenarioType.exception: "异常",
    ScenarioType.business_rule: "业务规则", ScenarioType.combination: "组合",
}


def design_hints(req: Requirement) -> str:
    """把上述推导结果渲染成提供给 LLM 的“测试设计建议”。"""
    lines: list[str] = []
    bounds = extract_bounds(req)
    if bounds:
        lines.append("【边界值分析】（取值指用户输入值或“操作完成后”的数量；"
                     "若约束针对系统状态，如“在借最多 5 本”，应设计为“已有 4 本再借 1 本 / 已有 5 本再借 1 本”，"
                     "不要构造违反约束、系统中不可能存在的前置状态）")
        for b in bounds:
            pts = boundary_points(b)
            if pts:
                lines.append(f"- {b.subject}：" + "，".join(f"{p.value}（{p.expectation}）" for p in pts))
    eq = equivalence_classes(req)
    if eq:
        lines.append("【等价类划分】")
        lines += [f"- {e}" for e in eq]
    table = decision_table(req)
    if table:
        lines.append("【决策表（约简）】")
        lines += [f"- 规则{i + 1}：{c} → {r}" for i, (c, r) in enumerate(table)]
    if req.preconditions:
        lines.append("【前置条件不满足】")
        lines += [f"- 不满足：{p.content}" for p in req.preconditions]
    expected = expected_scenario_types(req)
    lines.append("【至少应覆盖的场景类型】" + "、".join(f"{t.value}({TYPE_LABEL[t]})" for t in expected))
    return "\n".join(lines)
