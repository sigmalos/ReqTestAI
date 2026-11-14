"""分任务 Prompt 模板（选题报告第 5.2 节）。

各 Prompt 遵循相同的设计原则：明确角色定位、给出分步任务、显式禁止编造原文之外的业务规则
或预期行为、要求对不确定内容进行标记，并要求按指定 JSON Schema 输出。
"""

from __future__ import annotations

import json

from pydantic import BaseModel

from ..metamodel import QualityReport, RequirementModel, ReviewResult, ScenarioSet, TestCaseSet
from .structured import schema_for_prompt

CERTAINTY_RULES = """确定性标注规则（certainty）：
- explicit（原文明确）：原文中有直接、明确的表述；
- inferred（模型推断）：原文没有直接写出，但根据上下文或行业常识推断得到；
- to_confirm（待确认）：原文有所提及但信息不完整、存在歧义，需要需求方确认。
严禁把 inferred / to_confirm 的内容标记为 explicit。"""


CONFIRM_RULE = """待确认的判定口径：只有当需求无法确定“核心结论”（操作成功还是被拒绝、计算出的数值、状态如何变化）时，
才标记为待确认（to_confirm）。若核心结论可以由需求确定（例如“最多 5 本”可确定已借 5 本时再借会被拒绝），
仅提示文案、错误码等细节未规定，则保持确定（explicit / confirmed），并在预期结果中注明“（提示文案待确认）”。"""


def _sys(role: str) -> dict:
    return {"role": "system", "content": role + "\n你只输出一个合法的 JSON 对象，不输出任何解释文字或 Markdown。"}


def _json(obj) -> str:
    if isinstance(obj, BaseModel):
        return obj.model_dump_json(exclude_none=True, exclude_defaults=False)
    return json.dumps(obj, ensure_ascii=False, default=lambda o: o.model_dump(mode="json"))


# --------------------------------------------------------------------------- 1. 需求理解
def analysis_messages(requirement_text: str, clarifications: list[dict] | None = None) -> list[dict]:
    clar = ""
    if clarifications:
        lines = [f"- 问题：{c['question']}\n  答复：{c['answer']}" for c in clarifications]
        clar = ("\n\n【需求澄清记录】以下答复来自需求方，视为原文明确（explicit）的信息，"
                "请据此更新相关需求条目，并把对应信息的 source_text 写为“澄清：<答复>”：\n" + "\n".join(lines))
    user = f"""请分析以下软件需求，并完成以下任务：
1. 将需求拆分为独立、原子、可单独测试的需求条目（一条需求只描述一个功能或一条规则）；
2. 识别每条需求的功能描述、参与者、前置条件和正常情况下的预期行为（expected_behavior）；
3. 提取业务规则（business_rules）和数量、时间、范围等约束条件（constraints）；
4. 识别输入参数（inputs）：只列出用户可直接输入或选择的参数；原文明确给出合法取值范围或长度限制时，
   填写 min_value/max_value 或 min_length/max_length（由系统计算得到的量，如逾期天数，不要填写取值范围）；
5. 若原文说明了失败或异常时系统的行为，填写 error_handling；未说明的不要编造；
6. 识别需求中可能存在的歧义和缺失条件，写入该需求的 open_questions；
7. 不要自行补充原文中没有明确规定的业务规则；确需补充的推断内容必须标记为 inferred 或 to_confirm；
8. source_text 必须是原始需求中与该条目对应的逐字摘录；
9. 识别需求之间的依赖关系（depends_on，填写需求编号）。

{CERTAINTY_RULES}

需求编号使用 REQ-001、REQ-002 … 的格式，按原文顺序编号；每条需求必须填写不超过 20 字的 title。

输出 JSON Schema：
{schema_for_prompt(RequirementModel)}

原始需求：
<<<
{requirement_text.strip()}
>>>{clar}"""
    return [_sys("你是一名具有丰富经验的软件需求分析工程师，熟悉 ISO/IEC/IEEE 29148 需求规格规范。"),
            {"role": "user", "content": user}]


# --------------------------------------------------------------------------- 2. 质量检查
def quality_messages(requirement_text: str, model: RequirementModel) -> list[dict]:
    user = f"""请对下面由模型抽取得到的结构化需求进行质量检查，识别会影响测试用例设计的问题。
检查维度：
- incompleteness（完整性）：是否缺少关键条件，例如计算方式、阈值、状态、时间口径未说明；
- ambiguity（明确性）：是否存在模糊词语，例如“尽快、适当、较多、一般、友好、合理”；
- inconsistency（一致性）：需求之间或需求内部是否存在逻辑冲突；
- untestability（可测试性）：是否无法确定预期结果，例如未说明失败时的返回结果。

要求：
1. 每个问题必须指向具体的需求编号（全局问题 requirement_id 为 null），并在 evidence 中引用原文或模型片段；
2. 为每个问题给出 1~3 个需求方可以直接回答的澄清问题（clarification_questions）；
3. 只报告真实存在、会影响测试设计的问题，不要为了凑数而报告；同一问题不要重复报告；
4. 不要假设原文没有的业务规则作为“正确答案”，只指出缺失或冲突。

输出 JSON Schema：
{schema_for_prompt(QualityReport)}

原始需求：
<<<
{requirement_text.strip()}
>>>

结构化需求模型：
{_json(model)}"""
    return [_sys("你是一名严谨的需求评审专家。"), {"role": "user", "content": user}]


# --------------------------------------------------------------------------- 3. 测试场景
def scenario_messages(requirement: BaseModel, context: list[str], design_hints: str,
                      issues: list[BaseModel] | None) -> list[dict]:
    issue_text = ""
    if issues:
        issue_text = "\n该需求已识别的质量问题（与之相关的场景预期结果必须标记为 to_confirm）：\n" + "\n".join(
            f"- [{i.type.value}] {i.description}" for i in issues)
    user = f"""请根据结构化需求生成测试场景。场景分为五类：
- normal：正常输入下功能能否正确执行；
- boundary：输入接近或处于约束边界时的系统行为；
- exception：非法输入、不满足前置条件时的系统行为；
- business_rule：业务约束是否被正确执行；
- combination：多个条件共同作用时的系统行为。

要求：
1. 结合等价类划分、边界值分析、决策表、状态迁移等方法，在 design_method 中写明所用方法；
2. 下方“测试设计建议”由工具根据需求模型自动推导，请逐条落实为场景；
3. 每个场景的 expected_outcome 必须能从需求条目中得到支持，并在 basis 中写明依据；
   场景的前置状态必须是系统中可能真实存在的状态（不要构造“已在借 6 本”“续借次数为 2”这类违反约束、不可达的状态）；
4. 需求中没有明确规定的预期行为不得编造：此类场景的 certainty 标记为 to_confirm，并在 expected_outcome 中写明“待确认：…”；
{CONFIRM_RULE}
5. 场景数量以落实设计建议为准，一般 4～10 个；场景之间不要重复或仅措辞不同；
6. requirement_ids 至少包含 {getattr(requirement, 'id', '')}，若场景同时验证其他需求可一并列出。

{CERTAINTY_RULES}

输出 JSON Schema：
{schema_for_prompt(ScenarioSet)}

目标需求：
{_json(requirement)}

测试设计建议：
{design_hints}
{issue_text}
同一系统的其他需求（仅供参考上下文）：
{chr(10).join(context) or '无'}"""
    return [_sys("你是一名专业的软件测试设计工程师，精通黑盒测试设计方法。"),
            {"role": "user", "content": user}]


# --------------------------------------------------------------------------- 4. 测试用例
def testcase_messages(requirement: BaseModel, scenarios: list[BaseModel]) -> list[dict]:
    user = f"""请根据结构化需求和测试场景生成标准化测试用例。要求：
1. 每个测试场景至少转换为一条测试用例，scenario_id 填写对应场景编号，type 与场景类型一致；
2. 每条测试用例必须包含前置条件、具体的测试步骤、具体的输入数据（test_data，给出明确取值）和可判定的预期结果；
3. 每条测试用例必须在 requirement_ids 中关联对应的需求编号；
4. 不允许编造需求中没有明确规定的预期行为；场景为 to_confirm 或预期结果无法从需求确定时，certainty 标记为 to_confirm；
{CONFIRM_RULE}
5. 优先级：核心正常流程与关键约束为 high，一般异常为 medium，次要情形为 low。

输出 JSON Schema：
{schema_for_prompt(TestCaseSet)}

结构化需求：
{_json(requirement)}

测试场景：
{_json([s.model_dump(mode='json') for s in scenarios])}"""
    return [_sys("你是一名专业的软件测试工程师。"), {"role": "user", "content": user}]


# --------------------------------------------------------------------------- 5. 一致性检查
def review_messages(requirement: BaseModel, cases: list[BaseModel]) -> list[dict]:
    user = f"""请检查下列测试用例与结构化需求的一致性，并补充遗漏的测试。
对每条用例（按 case_id）检查：
- 测试输入是否满足或有意违反需求约束，与用例类型是否相符；
- 预期结果是否能从需求条目中得到支持（核心结论不能支持则 certainty=to_confirm，否则为 confirmed）；
- 步骤是否与需求描述一致。
发现问题时 consistent=false 并在 problems 中简要说明。

仅当需求中的某条前置条件、业务规则、约束或异常处理确实没有被任何用例验证时，才在 supplementary_cases 中补充测试用例
（格式与测试用例相同，id 留空，最多 3 条）；没有遗漏则返回空数组。
不要补充与已有用例输入数据相同或只是措辞不同的测试，也不要为“空值”“缺失”“不存在”等同一类无效输入分别补充多条。

输出 JSON Schema：
{schema_for_prompt(ReviewResult)}

结构化需求：
{_json(requirement)}

测试用例：
{_json([c.model_dump(mode='json') for c in cases])}"""
    return [_sys("你是一名资深测试评审专家。"), {"role": "user", "content": user}]


# --------------------------------------------------------------------------- 6. 覆盖补充
def supplement_messages(requirement: BaseModel, missing_types: list[str],
                        existing_titles: list[str]) -> list[dict]:
    user = f"""覆盖分析发现以下需求的测试不充分，缺少的测试场景类型为：{', '.join(missing_types)}。
请针对缺少的场景类型补充测试用例，要求：
1. 每种缺少的类型至少补充一条用例，type 取值为对应类型；
2. 不要与已有用例重复；
3. 每条用例关联需求编号 {getattr(requirement, 'id', '')}，并包含前置条件、步骤、具体输入数据和预期结果；
4. 不允许编造需求中没有规定的预期行为，无法确定时 certainty 标记为 to_confirm。

输出 JSON Schema：
{schema_for_prompt(TestCaseSet)}

结构化需求：
{_json(requirement)}

已有用例标题：
{chr(10).join('- ' + t for t in existing_titles) or '无'}"""
    return [_sys("你是一名专业的软件测试工程师。"), {"role": "user", "content": user}]


# --------------------------------------------------------------------------- 基线：直接生成
def direct_messages(requirement_text: str) -> list[dict]:
    """实验组 B / 消融版本一：不经过结构化建模，直接由原始需求生成测试用例。"""
    user = f"""请根据以下软件需求直接生成测试用例。每条测试用例包含编号、名称、关联需求、测试类型、
前置条件、测试步骤、输入数据和预期结果。关联需求（requirement_ids）按原文中需求出现的顺序编号为 REQ-001、REQ-002 …；
测试类型取 normal/boundary/exception/business_rule/combination 之一。

输出 JSON Schema：
{schema_for_prompt(TestCaseSet)}

软件需求：
<<<
{requirement_text.strip()}
>>>"""
    return [_sys("你是一名专业的软件测试工程师。"), {"role": "user", "content": user}]
