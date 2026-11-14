# ReqTestAI 系统设计

本文档对应选题报告第 4、5、6 章，说明实现中的具体设计以及与报告相比的细化之处。

## 1. 总体架构

```mermaid
flowchart TB
  U[用户] --> FE[Vue 3 + Element Plus 前端]
  FE -->|REST /api| API[FastAPI 接口层 api/routes.py]
  API --> WF[交互式工作流 services/workflow.py]
  API --> JOB[后台任务 services/jobs.py]
  JOB --> WF
  WF --> ENG[处理引擎 engine/*]
  ENG --> LLM[LLM 服务层 llm/*<br/>Prompt 模板 · 结构化输出校验 · 反馈修正]
  LLM --> GW[(OpenAI 兼容网关<br/>DeepSeek / Qwen / GLM ...)]
  WF --> REPO[repository.py]
  REPO --> DB[(SQLite)]
  API --> EXP[exporter.py<br/>Markdown / Excel / CSV / JSON]
```

| 层次（报告图 4-2） | 实现 |
| --- | --- |
| 用户交互层 | `frontend/`：项目管理、需求分析、测试用例、覆盖率分析、报告导出、设置 |
| 业务逻辑层 | `api/`、`services/workflow.py`、`services/jobs.py` |
| LLM 服务层 | `llm/client.py`、`llm/structured.py`、`llm/prompts.py` |
| 数据与模型层 | `metamodel.py`（核心制品）、`db/orm.py` |
| 结果展示层 | 前端图表与追踪矩阵、`services/exporter.py` |

`engine/` 是与存储无关的纯函数层，Web 工作流和实验脚本共用同一套引擎，保证“工具里看到的”与“实验测到的”是同一个实现。

## 2. 结构化需求元模型（`metamodel.py`）

```mermaid
classDiagram
  class Requirement {
    id: REQ-001
    title, type, description, priority
    preconditions: ModelItem[]
    inputs: InputField[]
    business_rules: ModelItem[]
    constraints: ModelItem[]
    expected_behavior: ModelItem[]
    error_handling: ModelItem[]
    source_text
    depends_on: str[]
    certainty
    open_questions: str[]
  }
  class ModelItem { content; certainty }
  class InputField { name; data_type; min/max_value; min/max_length; allowed_values }
  class RequirementIssue { id; requirement_id; type; severity; description; evidence; clarification_questions }
  class TestScenario { id; requirement_ids; type; design_method; conditions; expected_outcome; basis; certainty }
  class TestCase { id; title; requirement_ids; scenario_id; type; preconditions; steps; test_data; expected_result; certainty }
  class Certainty { <<enum>> explicit / inferred / to_confirm }
  Requirement "1" *-- "*" ModelItem
  Requirement "1" *-- "*" InputField
  Requirement "1" -- "*" RequirementIssue
  Requirement "1" -- "*" TestScenario : 派生
  TestScenario "1" -- "*" TestCase : 实例化
  Requirement "*" -- "*" TestCase : 追踪
```

- **确定性标注**：每个条目都带 `certainty`，区分原文明确、模型推断和待确认，模型推断的内容不会被当作已确认需求。
- **宽松归一化**：枚举支持中文别名（如“边界”→`boundary`），常见同义键名（`name`→`title`、`expected`→`expected_result`）自动映射，需求编号统一为 `REQ-001`。这把 LLM 输出的一次通过率提高了不少，必需字段与引用关系仍然严格校验。
- **运行期记录** `TestCaseRecord` 在 `TestCase` 基础上增加来源（generated/review/supplement/direct/manual）、状态（active/duplicate/needs_review/invalid）、补充轮次和审查意见。

## 3. 处理流水线（`engine/pipeline.py`）

| 阶段 | 实现 | 是否调用 LLM |
| --- | --- | --- |
| 1 需求理解 | `analyzer.analyze_requirements`：结构化抽取 → 语义校验（编号唯一、依赖有效）→ 按原文顺序重编号 → 核验 `source_text` | 是（1 次） |
| 2 质量检查 | `quality.rule_check` + `quality.llm_check` → `merge_issues` 去重合并 | 是（1 次） |
| 3 测试设计推导 | `design_methods.design_hints`：边界值、等价类、约简决策表、应覆盖场景类型 | 否 |
| 4 场景生成 | `generator.generate_scenarios`，每条需求并行 | 是（每需求 1 次） |
| 5 用例生成 | `generator.generate_cases`，校验每个场景都有用例 | 是（每需求 1 次） |
| 6 一致性检查 | `generator.review_cases`：标注不一致 / 待确认，补充遗漏用例 | 是（每需求 1 次） |
| 7 去重 | `dedup.mark_duplicates`：输入数据相同时比较步骤与预期；数据不同（如边界值 4/5/6）则不视为重复 | 否 |
| 8 覆盖分析 | `coverage.analyze_coverage` | 否 |
| 9 覆盖反馈 | `pipeline.run_coverage_feedback`：对未覆盖或缺少场景类型的需求补充，最多 N 轮 | 是 |

`PipelineOptions` 的四个开关（结构化、质量检查、一致性检查、覆盖反馈）对应消融实验的各版本，见 `ABLATION_PRESETS`。

### 3.1 由模型确定性推导测试设计（报告图 4-3）

| 需求模型字段 | 设计方法 | 场景类型 |
| --- | --- | --- |
| `inputs.min/max`、约束文本中的“最多 / 至少 / 不超过 / 8-20 位 …” | 边界值分析（例如“最多 5 本”取 0、4、5、6） | boundary |
| `inputs.allowed_values`、必填参数 | 等价类划分 | normal / exception |
| `preconditions` | 前置条件不满足 | exception |
| `business_rules` | 决策表 | business_rule |
| 两个及以上条件 | 约简决策表（全部满足 + 每次只有一个条件不满足） | combination |

同一份需求模型总是推导出相同的设计建议，LLM 只负责把建议写成具体场景。覆盖分析用同一套规则判断某条需求“应当”具备哪些场景类型，据此识别“部分覆盖”。

### 3.2 结构化输出与反馈修正（报告图 5-1）

`llm/structured.generate_structured`：

1. 调用模型（启用 `response_format=json_object`，不支持时自动降级）；
2. 容错提取 JSON（代码块、前后说明文字、末尾多余逗号）；
3. Pydantic 结构校验，再执行阶段相关的语义校验；
4. 失败时把错误逐条回填给模型，要求输出修正后的完整 JSON，最多 *k* 次（`MAX_REPAIR_ATTEMPTS`，默认 2）；
5. 超过上限时：结构合法但语义仍有问题的结果带 `unresolved_errors` 返回，由调用方标记“待人工处理”；结构本身不合法则抛出 `StructuredOutputError`。

每次调用都会记录阶段、模型、token、耗时、尝试次数和修正原因，结果写入 `llm_call` 表，并展示在覆盖率页面的“LLM 调用统计”中。

### 3.3 质量检查的规则部分

| 维度 | 规则 |
| --- | --- |
| 明确性 | 模糊词词表：尽快、适当、合理、较多、友好 … |
| 完整性 | 标记为待确认的条目、分析阶段记录的 `open_questions` |
| 可测试性 | 缺少预期行为；带约束的需求未说明失败反馈（汇总为一条全局问题，避免逐条重复） |
| 一致性 | 同一“最多 / 至少 + 对象”在不同需求中出现不同数值 |

规则问题与 LLM 问题合并：如果同一需求、同一类型已有 LLM 问题，就把规则问题的澄清问题并入其中。

## 4. 交互式工作流（`services/workflow.py`）

- **需求澄清回路**：用户在问题卡片上填写答复后，点击“带澄清重新分析”，答复会作为“需求澄清记录”（视为原文明确）注入分析 Prompt；澄清历史保存在项目中，之后每次分析都会带上。
- **覆盖反馈回路**：在生成阶段自动执行，也可以在覆盖率页面手动触发补充。
- **变更影响**：编辑需求后，该需求关联的有效用例会被标记为 `needs_review` 并附上原因；人工编辑过的用例视为已复核。
- **部分重新生成**：只替换指定需求的自动生成用例，手工用例始终保留。
- **后台任务**：LLM 调用期间不持有数据库会话；同一项目同一时间只允许一个任务运行；前端轮询任务进度和日志。

## 5. 数据库（`db/orm.py`）

```mermaid
erDiagram
  project ||--o{ requirement : contains
  project ||--o{ requirement_issue : has
  project ||--o{ test_scenario : has
  project ||--o{ test_case : has
  project ||--o{ llm_call : logs
  requirement ||--o{ requirement_case : ""
  test_case ||--o{ requirement_case : ""
```

| 表 | 说明 |
| --- | --- |
| `project` | 名称、描述、原始需求、状态、澄清记录（`options` JSON） |
| `requirement` | 需求编号、标题、类型、`structured_data`（完整需求模型 JSON）、来源核验、确认状态（unconfirmed / confirmed / modified / rejected） |
| `requirement_issue` | 问题编号、类型、严重度、证据、澄清问题、来源（rule / llm）、状态、答复 |
| `test_scenario` | 场景编号、关联需求、类型、设计方法、完整数据 |
| `test_case` | 用例全部字段、确定性、状态、来源、重复对象、审查意见、补充轮次 |
| `requirement_case` | 需求与用例的多对多追踪关系 |
| `llm_call` | 每次 LLM 调用的统计 |

报告中的五张主表之外，实现增加了 `test_scenario`（元模型中的 TestScenario）和 `llm_call`（用于实验中的耗时与 token 分析）两张表。

## 6. 接口

完整的交互式文档见运行时的 `/docs`。

| 接口 | 方法 | 功能 |
| --- | --- | --- |
| `/api/projects` | POST / GET | 创建项目 / 获取项目列表 |
| `/api/projects/upload` | POST | 上传 TXT / Markdown 创建项目 |
| `/api/projects/{id}` | GET / PUT / DELETE | 项目详情 / 更新 / 删除 |
| `/api/projects/{id}/document` | POST | 替换需求文档 |
| `/api/projects/{id}/llm-stats` | GET | LLM 调用统计 |
| `/api/samples`、`/api/samples/{key}/import` | GET / POST | 示例需求 |
| `/api/requirements/analyze` | POST | 分析自然语言需求（后台任务） |
| `/api/requirements` | GET / POST | 获取结构化需求 / 手工新增需求 |
| `/api/requirements/{id}` | GET / PUT / DELETE | 获取 / 编辑或确认 / 删除需求 |
| `/api/requirements/issues` | GET | 获取需求问题 |
| `/api/requirements/issues/{id}` | PUT | 答复 / 忽略问题 |
| `/api/testcases/generate` | POST | 生成测试用例（后台任务，可指定需求） |
| `/api/testcases` | GET / POST | 获取（可筛选）/ 手工新增用例 |
| `/api/testcases/{id}` | PUT / DELETE | 编辑 / 删除用例 |
| `/api/scenarios` | GET | 获取测试场景 |
| `/api/coverage/{project_id}` | GET | 覆盖分析 |
| `/api/coverage/{project_id}/supplement` | POST | 覆盖反馈补充（后台任务） |
| `/api/reports/export` | POST | 导出 md / csv / xlsx / json |
| `/api/jobs/{id}`、`/api/jobs` | GET | 任务进度 |
| `/api/settings`、`/api/models` | GET / PUT | 运行设置与可用模型 |

## 7. 模型选择与 token 控制

- 默认使用 `DeepSeek-V4.1-Flash`；设置页可以切换网关上的任意文本模型，并按 flash / 其他分组显示。
- `LLM_THINKING=false` 会按厂商下发关闭深度思考的参数（DeepSeek / GLM / Kimi 用 `thinking.type=disabled`，Qwen 用 `enable_thinking=false`）。实测在同一流水线上输出 token 约减少一半；网关不支持时自动降级。
- 每条需求的生成相互独立、并行执行（`LLM_CONCURRENCY`）。
