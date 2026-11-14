"""测试报告导出：Markdown / CSV / Excel / JSON（结构化需求模型制品）。"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..db.orm import Project
from ..engine.coverage import CoverageReport
from . import repository as repo

TYPE_CN = {"normal": "正常", "boundary": "边界", "exception": "异常", "business_rule": "业务规则",
           "combination": "组合"}
REQ_TYPE_CN = {"functional": "功能需求", "business_rule": "业务规则", "constraint": "约束",
               "non_functional": "非功能需求"}
ISSUE_CN = {"incompleteness": "完整性", "ambiguity": "明确性", "inconsistency": "一致性", "untestability": "可测试性"}
PRIORITY_CN = {"high": "高", "medium": "中", "low": "低"}
CERT_CN = {"explicit": "原文明确", "inferred": "模型推断", "to_confirm": "待确认", "confirmed": "已确认"}
STATUS_CN = {"active": "有效", "duplicate": "重复", "needs_review": "待复核", "invalid": "无效"}
COV_CN = {"full": "完全覆盖", "partial": "部分覆盖", "uncovered": "未覆盖"}

CASE_HEADERS = ["测试编号", "测试名称", "关联需求", "测试类型", "优先级", "前置条件", "测试步骤", "输入数据",
                "预期结果", "确定性", "状态", "来源"]


def _case_row(c) -> list[str]:
    return [
        c.id, c.title, "、".join(c.requirement_ids), TYPE_CN.get(c.type.value, c.type.value),
        PRIORITY_CN.get(c.priority.value, c.priority.value), "；".join(c.preconditions),
        "\n".join(f"{i}. {s}" for i, s in enumerate(c.steps, 1)),
        "；".join(f"{d.name}={d.value}" for d in c.test_data), c.expected_result,
        CERT_CN.get(c.certainty.value, c.certainty.value), STATUS_CN.get(c.status.value, c.status.value), c.source,
    ]


def _items(items) -> str:
    return "；".join(f"{i.content}" + ("" if i.certainty.value == "explicit" else f"〔{CERT_CN[i.certainty.value]}〕")
                    for i in items) or "—"


def _input_desc(f) -> str:
    parts = [f.data_type.value]
    if f.min_value is not None or f.max_value is not None:
        lo = "" if f.min_value is None else f"{f.min_value:g}"
        hi = "" if f.max_value is None else f"{f.max_value:g}"
        parts.append(f"取值 [{lo or '-∞'}, {hi or '+∞'}]")
    if f.min_length is not None or f.max_length is not None:
        parts.append(f"长度 [{f.min_length or 0}, {f.max_length if f.max_length is not None else '∞'}]")
    if f.allowed_values:
        parts.append("可选 " + "/".join(f.allowed_values))
    return f"{f.name}（{'，'.join(parts)}）"


def _md_cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", "<br>")


def to_markdown(project: Project, coverage: CoverageReport) -> str:
    reqs = [repo.requirement_from_row(r) for r in project.requirements]
    cases = [repo.case_from_row(r) for r in project.test_cases]
    out = [f"# {project.name} —— 需求分析与测试用例报告", "",
           f"> 由 ReqTestAI 生成于 {datetime.now():%Y-%m-%d %H:%M}。被测系统：{project.system_name or project.name}", ""]

    out += ["## 1. 覆盖率概览", "",
            "| 指标 | 数值 |", "| --- | --- |",
            f"| 有效需求总数 | {coverage.total_requirements} |",
            f"| 已覆盖需求数 | {coverage.covered_requirements} |",
            f"| 需求条目覆盖率 | {coverage.coverage_rate}% |",
            f"| 场景类型覆盖率 | {coverage.type_coverage_rate}% |",
            f"| 有效测试用例数 | {coverage.valid_cases}（重复 {coverage.duplicate_cases}，待确认 {coverage.to_confirm_cases}） |",
            ""]
    if coverage.uncovered_requirements:
        out += [f"**未覆盖需求：** {', '.join(coverage.uncovered_requirements)}", ""]

    out += ["## 2. 结构化需求", ""]
    for r in reqs:
        out += [f"### {r.id} {r.title}", "",
                f"- **类型**：{REQ_TYPE_CN.get(r.type.value, r.type.value)}　**优先级**：{PRIORITY_CN[r.priority.value]}"
                f"　**确定性**：{CERT_CN[r.certainty.value]}",
                f"- **描述**：{r.description}",
                f"- **前置条件**：{_items(r.preconditions)}",
                "- **输入**：" + ("；".join(_input_desc(f) for f in r.inputs) or "—"),
                f"- **业务规则**：{_items(r.business_rules)}",
                f"- **约束条件**：{_items(r.constraints)}",
                f"- **预期行为**：{_items(r.expected_behavior)}",
                f"- **异常处理**：{_items(r.error_handling)}",
                f"- **原文来源**：{r.source_text or '—'}", ""]

    issues = project.issues
    out += ["## 3. 需求问题与澄清建议", ""]
    if issues:
        out += ["| 编号 | 需求 | 类型 | 严重度 | 问题描述 | 澄清问题 | 状态 |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for i in issues:
            out.append(f"| {i.issue_id} | {i.requirement_id or '全局'} | {ISSUE_CN.get(i.type, i.type)} | "
                       f"{PRIORITY_CN.get(i.severity, i.severity)} | {_md_cell(i.description)} | "
                       f"{_md_cell('<br>'.join(i.clarification_questions))} | {i.status} |")
    else:
        out.append("未发现需求问题。")
    out.append("")

    out += ["## 4. 测试用例", "", "| " + " | ".join(CASE_HEADERS[:10]) + " |", "|" + " --- |" * 10]
    for c in cases:
        out.append("| " + " | ".join(_md_cell(x) for x in _case_row(c)[:10]) + " |")
    out.append("")

    out += ["## 5. 需求—测试用例追踪矩阵", "", "| 需求编号 | 需求 | 关联测试用例 | 已覆盖类型 | 缺少类型 | 覆盖状态 |",
            "| --- | --- | --- | --- | --- | --- |"]
    for it in coverage.items:
        out.append(f"| {it.requirement_id} | {_md_cell(it.title)} | {'、'.join(it.case_ids) or '无'} | "
                   f"{'、'.join(TYPE_CN.get(t, t) for t in it.covered_types) or '—'} | "
                   f"{'、'.join(TYPE_CN.get(t, t) for t in it.missing_types) or '—'} | {COV_CN[it.status]} |")
    out.append("")
    return "\n".join(out)


def to_csv(project: Project) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CASE_HEADERS)
    for row in project.test_cases:
        w.writerow(_case_row(repo.case_from_row(row)))
    return ("\ufeff" + buf.getvalue()).encode("utf-8")  # BOM 便于 Excel 正确识别中文


def _sheet(wb: Workbook, title: str, headers: list[str], rows: list[list], widths: list[int]) -> None:
    ws = wb.create_sheet(title)
    ws.append(headers)
    for r in rows:
        ws.append([str(x) if x is not None else "" for x in r])
    fill = PatternFill("solid", fgColor="1F4E79")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for i, wdt in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = wdt
    ws.freeze_panes = "A2"


def to_xlsx(project: Project, coverage: CoverageReport) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    reqs = [repo.requirement_from_row(r) for r in project.requirements]
    _sheet(wb, "结构化需求", ["需求编号", "标题", "类型", "描述", "前置条件", "业务规则", "约束条件", "预期行为",
                         "异常处理", "原文来源", "确认状态"],
           [[r.id, r.title, REQ_TYPE_CN.get(r.type.value), r.description, _items(r.preconditions),
             _items(r.business_rules), _items(r.constraints), _items(r.expected_behavior), _items(r.error_handling),
             r.source_text, row.confirm_status] for r, row in zip(reqs, project.requirements, strict=True)],
           [10, 18, 10, 30, 25, 25, 25, 25, 25, 30, 10])
    _sheet(wb, "需求问题", ["问题编号", "需求编号", "类型", "严重度", "问题描述", "澄清问题", "来源", "状态", "答复"],
           [[i.issue_id, i.requirement_id or "全局", ISSUE_CN.get(i.type), PRIORITY_CN.get(i.severity), i.description,
             "\n".join(i.clarification_questions), i.source, i.status, i.answer] for i in project.issues],
           [10, 10, 10, 8, 40, 40, 8, 10, 30])
    _sheet(wb, "测试用例", CASE_HEADERS, [_case_row(repo.case_from_row(r)) for r in project.test_cases],
           [10, 28, 14, 10, 8, 28, 40, 28, 36, 10, 8, 10])
    _sheet(wb, "覆盖分析", ["需求编号", "需求", "关联用例", "已覆盖类型", "应覆盖类型", "缺少类型", "覆盖状态"],
           [[it.requirement_id, it.title, "、".join(it.case_ids), "、".join(TYPE_CN.get(t, t) for t in it.covered_types),
             "、".join(TYPE_CN.get(t, t) for t in it.expected_types),
             "、".join(TYPE_CN.get(t, t) for t in it.missing_types), COV_CN[it.status]] for it in coverage.items]
           + [[], ["需求条目覆盖率", f"{coverage.coverage_rate}%"], ["场景类型覆盖率", f"{coverage.type_coverage_rate}%"]],
           [12, 30, 40, 24, 24, 20, 12])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_json(project: Project, coverage: CoverageReport) -> bytes:
    data = {
        "project": {"name": project.name, "system_name": project.system_name, "raw_text": project.raw_text},
        "requirements": [repo.requirement_from_row(r).model_dump(mode="json") for r in project.requirements],
        "issues": [repo.issue_from_row(i).model_dump(mode="json") | {"status": i.status, "answer": i.answer}
                   for i in project.issues],
        "scenarios": [repo.scenario_from_row(s).model_dump(mode="json") for s in project.scenarios],
        "test_cases": [repo.case_from_row(c).model_dump(mode="json") for c in project.test_cases],
        "coverage": coverage.model_dump(mode="json"),
    }
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
