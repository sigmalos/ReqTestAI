import pytest

from reqtestai.engine import design_methods as dm
from reqtestai.engine.analyzer import analyze_requirements, verify_sources
from reqtestai.engine.coverage import analyze_coverage
from reqtestai.engine.dedup import find_duplicates, mark_duplicates
from reqtestai.engine.pipeline import ABLATION_PRESETS, PipelineOptions, run_pipeline
from reqtestai.engine.quality import merge_issues, rule_check
from reqtestai.llm.structured import StructuredOutputError, extract_json, generate_structured
from reqtestai.metamodel import (
    CaseStatus,
    Certainty,
    IssueType,
    Requirement,
    RequirementModel,
    ScenarioType,
    TestCaseRecord,
    TestCaseSet,
)

from .fake_llm import ANALYSIS, LIBRARY_TEXT, FakeLLM


# --------------------------------------------------------------------------- 元模型
def test_metamodel_lenient_coercion():
    r = Requirement.model_validate({"id": "req2", "description": "x", "type": "功能需求",
                                    "preconditions": "已登录", "outputs": ["成功"]})
    assert r.id == "REQ-002"
    assert r.preconditions[0].content == "已登录" and r.preconditions[0].certainty == Certainty.explicit
    assert r.expected_behavior[0].content == "成功"  # outputs 是 expected_behavior 的别名


def test_testcase_aliases_and_data():
    c = TestCaseRecord.model_validate({"test_name": "t", "requirement_id": "REQ-1", "test_type": "边界",
                                       "test_steps": "s", "expected": ["a", "b"], "input_data": {"n": 5}})
    assert c.title == "t" and c.type == ScenarioType.boundary and c.expected_result == "a；b"
    assert c.test_data[0].name == "n" and c.test_data[0].value == "5"


# --------------------------------------------------------------------------- 结构化输出
def test_extract_json_tolerates_fences_and_trailing_commas():
    assert extract_json('说明```json\n{"a": [1, 2,],}\n```') == {"a": [1, 2]}
    assert extract_json('好的：{"a": 1} 以上') == {"a": 1}


async def test_repair_loop_feeds_back_errors():
    replies = iter(['{"test_cases": [{"title": "x"}]}',
                    '{"test_cases": [{"title": "x", "requirement_ids": ["REQ-001"], "type": "normal",'
                    ' "steps": ["s"], "expected_result": "ok"}]}'])
    llm = FakeLLM({"direct": lambda _: next(replies)})
    res = await generate_structured(llm, stage="direct", messages=[{"role": "user", "content": "q"}],
                                    schema=TestCaseSet, max_repair=2)
    assert res.attempts == 2 and not res.needs_manual
    assert "未通过校验" in llm.calls[1][1][-1]["content"]
    assert llm.records[-1].error.startswith("repaired")


async def test_repair_limit_raises_or_marks_manual():
    llm = FakeLLM({"direct": lambda _: "not json"})
    with pytest.raises(StructuredOutputError):
        await generate_structured(llm, stage="direct", messages=[{"role": "user", "content": "q"}],
                                  schema=TestCaseSet, max_repair=1)
    assert llm.stage_count("direct") == 2

    ok = ('{"test_cases": [{"title": "x", "requirement_ids": ["REQ-001"], "type": "normal",'
          ' "steps": ["s"], "expected_result": "ok"}]}')
    llm = FakeLLM({"direct": lambda _: ok})
    res = await generate_structured(llm, stage="direct", messages=[{"role": "user", "content": "q"}],
                                    schema=TestCaseSet, check=lambda v: ["永远失败"], max_repair=1)
    assert res.needs_manual and res.unresolved_errors == ["永远失败"]


# --------------------------------------------------------------------------- 测试设计方法
def _req(**kw) -> Requirement:
    return Requirement.model_validate({"id": "REQ-001", "description": "d", **kw})


def test_boundary_values_for_max_constraint():
    r = _req(constraints=["每个用户最多借阅 5 本图书"])
    bounds = dm.extract_bounds(r)
    assert len(bounds) == 1 and bounds[0].kind == "max" and bounds[0].high == 5
    values = [p.value for p in dm.boundary_points(bounds[0])]
    assert values == ["0本", "4本", "5本", "6本"]  # 与选题报告表 4-3 一致


def test_boundary_values_for_range_and_inputs():
    r = _req(constraints=["密码长度为 8-20 位"],
             inputs=[{"name": "年龄", "data_type": "integer", "min_value": 18, "max_value": 60}])
    kinds = {(b.low, b.high) for b in dm.extract_bounds(r)}
    assert (8, 20) in kinds and (18, 60) in kinds
    rng = next(b for b in dm.extract_bounds(r) if b.low == 18)
    assert [p.value for p in dm.boundary_points(rng)] == ["17", "18", "19", "59", "60", "61"]


def test_decision_table_and_expected_types():
    r = _req(preconditions=["用户已登录"], business_rules=["库存大于0", "无逾期未还图书"],
             constraints=["最多借阅 5 本"])
    rows = dm.decision_table(r)
    assert rows is not None and len(rows) == 4  # 全部满足 + 3 个单条件不满足
    types = dm.expected_scenario_types(r)
    assert types == [ScenarioType.normal, ScenarioType.boundary, ScenarioType.exception,
                     ScenarioType.business_rule, ScenarioType.combination]
    hints = dm.design_hints(r)
    assert "边界值分析" in hints and "决策表" in hints


# --------------------------------------------------------------------------- 质量检查
def test_rule_check_detects_four_dimensions():
    model = RequirementModel.model_validate({"requirements": [
        {"id": "REQ-001", "description": "系统应尽快响应查询", "source_text": "系统应尽快响应查询"},
        {"id": "REQ-002", "description": "每个用户最多借阅5本", "constraints": ["每个用户最多借阅5本"],
         "expected_behavior": ["拒绝"]},
        {"id": "REQ-003", "description": "每个用户最多借阅10本", "constraints": ["每个用户最多借阅10本"],
         "expected_behavior": ["拒绝"]},
    ]})
    types = {(i.requirement_id, i.type) for i in rule_check(model)}
    assert ("REQ-001", IssueType.ambiguity) in types
    assert ("REQ-001", IssueType.untestability) in types
    assert any(t == IssueType.inconsistency for _, t in types)
    # 有约束但未说明失败时的处理：汇总为一条全局可测试性问题
    glob = [i for i in rule_check(model) if i.requirement_id is None and i.type == IssueType.untestability]
    assert len(glob) == 1 and "REQ-002" in glob[0].description and "REQ-003" in glob[0].description


def test_merge_issues_deduplicates_rule_and_llm():
    model = RequirementModel.model_validate(ANALYSIS)
    rules = rule_check(model)
    from reqtestai.metamodel import RequirementIssue
    llm = [RequirementIssue(requirement_id="REQ-004", type="incompleteness", description="罚款计算方式未说明",
                            clarification_questions=["罚款按天还是按小时计算？"])]
    merged = merge_issues(rules, llm)
    req4 = [i for i in merged if i.requirement_id == "REQ-004" and i.type == IssueType.incompleteness]
    assert len(req4) == 1 and req4[0].source == "llm"
    assert [i.id for i in merged] == [f"ISS-{n:03d}" for n in range(1, len(merged) + 1)]


# --------------------------------------------------------------------------- 去重与覆盖
def _case(cid, rid, t="normal", data=None, exp="成功", title=None):
    return TestCaseRecord.model_validate({"id": cid, "title": title or f"用例{cid}", "requirement_ids": [rid],
                                         "type": t, "steps": ["选择图书并点击借阅"], "test_data": data or {},
                                         "expected_result": exp})


def test_dedup_keeps_boundary_values_distinct():
    a = _case("TC-001", "REQ-002", "boundary", {"当前借阅数量": "4"}, "借阅成功")
    b = _case("TC-002", "REQ-002", "boundary", {"当前借阅数量": "5"}, "借阅成功")
    c = _case("TC-003", "REQ-002", "boundary", {"当前借阅数量": "4"}, "借阅成功。")
    assert find_duplicates([a, b, c]) == {"TC-003": "TC-001"}
    cases = [a, b, c]
    assert mark_duplicates(cases) == 1 and c.status == CaseStatus.duplicate and c.duplicate_of == "TC-001"


def test_coverage_example_from_report():
    model = RequirementModel.model_validate(ANALYSIS)
    cases = [_case("TC-001", "REQ-001"), _case("TC-002", "REQ-001", "exception"),
             _case("TC-003", "REQ-002", "boundary"), _case("TC-004", "REQ-002"), _case("TC-005", "REQ-004")]
    dup = _case("TC-006", "REQ-003")
    dup.status = CaseStatus.duplicate  # 重复用例不计入覆盖
    report = analyze_coverage(model.requirements, cases + [dup])
    assert report.coverage_rate == 75.0  # 3/4，与选题报告示例一致
    assert report.uncovered_requirements == ["REQ-003"]
    assert report.duplicate_cases == 1 and report.valid_cases == 5
    req2 = next(i for i in report.items if i.requirement_id == "REQ-002")
    assert "boundary" in req2.covered_types


def test_source_verification():
    model = RequirementModel.model_validate(ANALYSIS)
    model.requirements[0].source_text = "管理员可以删除用户"
    v = verify_sources(model, LIBRARY_TEXT)
    assert v["REQ-001"] is False and v["REQ-002"] is True


# --------------------------------------------------------------------------- 流水线
async def test_analysis_renumbers_and_validates():
    res = await analyze_requirements(FakeLLM(), LIBRARY_TEXT)
    assert [r.id for r in res.model.requirements] == ["REQ-001", "REQ-002", "REQ-003", "REQ-004"]
    assert res.model.requirements[1].depends_on == ["REQ-001"]


async def test_full_pipeline_with_coverage_feedback():
    llm = FakeLLM()
    res = await run_pipeline(llm, LIBRARY_TEXT, PipelineOptions())
    assert res.requirement_model and len(res.requirement_model.requirements) == 4
    assert res.issues and all(i.id.startswith("ISS-") for i in res.issues)
    assert len({c.id for c in res.test_cases}) == len(res.test_cases)
    assert all(c.requirement_ids for c in res.test_cases)
    assert res.coverage and res.coverage.coverage_rate == 100.0
    assert llm.stage_count("supplement") > 0 and res.feedback_rounds >= 1
    assert any(c.source == "supplement" for c in res.test_cases)
    assert any(c.source == "review" for c in res.test_cases)
    # 场景依据为待确认时，用例同样待确认
    assert any(c.certainty.value == "to_confirm" for c in res.test_cases)
    assert res.coverage.type_coverage_rate > 90


async def test_ablation_presets_switch_stages():
    llm = FakeLLM()
    res = await run_pipeline(llm, LIBRARY_TEXT, ABLATION_PRESETS["v1_direct"])
    assert res.requirement_model is None and len(res.test_cases) == 2
    assert llm.stage_count("analysis") == 0 and llm.stage_count("direct") == 1

    llm = FakeLLM()
    res = await run_pipeline(llm, LIBRARY_TEXT, ABLATION_PRESETS["v2_structured"])
    assert llm.stage_count("quality") == 0 and llm.stage_count("supplement") == 0 and res.issues == []

    llm = FakeLLM()
    await run_pipeline(llm, LIBRARY_TEXT, ABLATION_PRESETS["v3_structured_quality"])
    assert llm.stage_count("quality") == 1 and llm.stage_count("supplement") == 0
    scenario_prompt = next(m for s, m in llm.calls
                           if s == "scenario" and '"id":"REQ-004"' in m[-1]["content"].split("目标需求：")[1][:200])
    assert "质量问题" in scenario_prompt[-1]["content"]


# --------------------------------------------------------------------------- 实验评估
async def test_evaluate_run_metrics():
    import json as _json

    from reqtestai.evaluation import evaluate_run

    reference = {
        "reference_requirements": [
            {"id": "R1", "description": "借阅", "test_points": [{"id": "R1-P1", "type": "normal", "description": "x"}]},
            {"id": "R2", "description": "上限", "test_points": [{"id": "R2-P1", "type": "boundary", "description": "y"},
                                                               {"id": "R2-P2", "type": "boundary", "description": "z"}]},
        ],
        "reference_issues": [{"id": "I1", "requirement_id": "R2", "type": "ambiguity", "description": "q"}],
    }

    def judge_cases(text):
        ids = sorted(set(__import__("re").findall(r'"case_id": "(TC-\d+)"', text)))
        return {"judgments": [{"case_id": i, "valid": i != ids[-1], "requirement_ids": ["R1"] if n == 0 else ["R2"],
                               "test_points": ["R1-P1"] if n == 0 else ["R2-P1"]} for n, i in enumerate(ids)]}

    judge = FakeLLM({
        "judge_cases": judge_cases,
        "judge_extraction": lambda _: {"matches": [{"reference_id": "R1", "correct": True},
                                                   {"reference_id": "R2", "correct": False}]},
        "judge_issues": lambda _: {"judgments": [{"issue_id": "ISS-001", "matched_reference": "I1", "valid": True},
                                                 {"issue_id": "ISS-002", "matched_reference": None, "valid": False}]},
    })
    from reqtestai.metamodel import RequirementIssue
    cases = [_case("TC-001", "REQ-001"), _case("TC-002", "REQ-002", "boundary", {"n": "4"}),
             _case("TC-003", "REQ-002", "boundary", {"n": "4"})]
    issues = [RequirementIssue(id="ISS-001", type="ambiguity", description="a"),
              RequirementIssue(id="ISS-002", type="ambiguity", description="b")]
    res = await evaluate_run(judge, "原文", reference, cases=cases, model=RequirementModel.model_validate(ANALYSIS),
                             issues=issues, seconds=12.3)
    m = res["metrics"]
    assert m["case_validity"] == round(2 / 3 * 100, 2)
    assert m["requirement_coverage"] == 100.0 and m["test_point_coverage"] == round(2 / 3 * 100, 2)
    assert m["duplicate_rate"] == round(1 / 3 * 100, 2)
    assert m["extraction_accuracy"] == 50.0
    assert m["issue_precision"] == 50.0 and m["issue_recall"] == 100.0
    assert m["test_point_coverage_by_type"] == {"normal": 100.0, "boundary": 50.0}
    _json.dumps(res)  # 可序列化
