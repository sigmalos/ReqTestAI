<p align="center">
  <img src="assets/favicon.svg" width="72" height="72" alt="">
</p>

<h1 align="center">ReqTestAI</h1>

<p align="center">
  <strong>基于大语言模型的需求理解与测试用例生成工具</strong><br>
  《模型驱动的软件开发》课程项目
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#工作原理">工作原理</a> ·
  <a href="#命令行">命令行</a> ·
  <a href="#实验评估">实验评估</a> ·
  <a href="docs/design.md">系统设计</a>
</p>

ReqTestAI 将自然语言需求转成**结构化需求模型**，再根据模型中的规则与约束生成测试场景和用例。你可以追溯每条用例的需求来源，找出遗漏的场景，并在需求变更后复核受影响的用例。

![图书借阅系统的覆盖率分析页面，展示需求覆盖率、场景类型分布和用例来源](assets/coverage.png)

在这次[图书借阅实验](experiments/results/main/raw/library/C_full.json)中，8 条需求都关联了测试用例，但 66 条有效用例中仍有 31 条待确认。**需求覆盖率**反映有多少需求关联了用例，无法据此判断测试是否通过。

## 工作原理

项目采用模型驱动工程（MDE）的方法，用结构化需求模型连接需求分析和测试设计。大语言模型（LLM）提取需求，规则引擎推导边界值、等价类和约简决策表，LLM 再据此生成场景和用例。

![处理流程从需求理解、结构化建模和质量检查，到测试设计、场景与用例生成、一致性检查和覆盖分析。用户澄清后重新分析需求，补充用例后重新计算覆盖率。](assets/workflow.svg)

<p align="center">
  <a href="assets/workflow.svg">查看流程大图</a> ·
  <a href="assets/workflow.drawio">draw.io 源文件</a>
</p>

### 从一条需求到一条用例

> 每个用户同时在借的图书最多 5 本。
>
> 摘自[图书借阅系统需求说明](experiments/datasets/library/requirements.md)第 2 条

| 阶段 | 示例 |
| --- | --- |
| 结构化需求 `REQ-002` | 每位用户同时在借的图书数量上限为 5 本。 |
| 边界值分析 | 取 0、4、5、6 本，分别检查下限、接近上限、达到上限和超出上限的情况。 |
| 测试用例 `TC-009` | 用户已登录，当前在借 4 本。选择一本库存为 1 的图书，提交借阅请求。 |
| 预期结果 | 借阅成功，用户在借数量从 4 本变为 5 本。 |
| 待澄清问题 | 已逾期但尚未归还的图书是否计入 5 本限额？ |

### 核心功能

- **导入与建模**　支持直接输入、上传 TXT 或 Markdown 文件，以及导入内置示例。系统提取前置条件、参数范围、业务规则、约束、预期行为、异常处理和依赖关系。
- **来源与质量**　核验原文出处，区分「原文明确」「模型推断」「待确认」。结合规则和 LLM 检查完整性、明确性、一致性与可测试性，并提出澄清问题。
- **场景与用例**　覆盖正常、边界、异常、业务规则和组合场景。生成用例后检查一致性、补充遗漏并标记重复项。
- **覆盖与追踪**　通过追踪矩阵查看需求与用例的多对多关系，找出尚未覆盖的需求及缺失的场景类型，针对缺口补充用例。
- **变更与复核**　修改需求后，关联用例自动标为「待复核」。可单独为变更的需求重新生成用例。

系统通过 JSON Schema 约束模型输出，用 Pydantic 校验结构，并检查编号和引用关系。校验失败时，系统将错误反馈给模型，默认最多修正 2 次。

## 快速开始

- **后端**　Python 3.11+、[uv](https://docs.astral.sh/uv/getting-started/installation/) 和兼容 OpenAI API 的模型服务。
- **前端**　Node.js（`^20.19.0` 或 `>=22.12.0`）和 npm。仅使用[命令行](#命令行)时可跳过前端。

### 1. 配置模型

首次使用时，在项目根目录复制 [`.env.example`](.env.example) 为 `.env`。已有配置可直接编辑。

```bash
cp -n .env.example .env
```

在 `.env` 中填写网关地址、密钥和网关支持的模型名称。地址末尾的 `/v1` 可省略。

```dotenv
MODEL_BASE_URL=https://your-gateway.example.com
MODEL_API_KEY=your-api-key
MODEL_NAME=DeepSeek-V4.1-Flash
LLM_THINKING=false
```

> [!IMPORTANT]
> 需求分析和用例生成会将需求内容发送给配置的模型服务，可能产生费用。请妥善保管密钥，避免提交 `.env`。

### 2. 启动服务

打开两个终端，均从项目根目录开始。

**终端一 · FastAPI 后端**

```bash
cd backend
uv sync
uv run reqtestai serve
```

**终端二 · Vue 前端**

```bash
cd frontend
npm ci
npm run dev
```

打开 [Web 界面](http://localhost:5173) 创建项目。开发服务器会将 `/api` 请求转发到后端。可通过 [API 文档](http://127.0.0.1:8000/docs) 查看接口，通过 [健康检查](http://127.0.0.1:8000/api/health) 确认服务状态。

<details>
<summary>由后端直接托管前端页面</summary>

从根目录执行以下命令。先构建前端，再启动后端，以便 FastAPI 加载 `frontend/dist`。

```bash
cd frontend
npm ci
npm run build
cd ../backend
uv run reqtestai serve
```

访问 <http://127.0.0.1:8000>，无需单独运行 Vite。

</details>

### 3. 生成第一组测试用例

1. 在 **项目** 页选择 **新建项目 → 示例需求 → 图书借阅系统**，点击 **创建**。
2. 在 **需求分析** 页点击 **开始需求分析**，核对需求并回答澄清问题。必要时选择 **带澄清重新分析**，再确认或排除需求。
3. 在 **测试用例** 页点击 **生成测试用例**，选择是否参考质量检查结果，以及是否启用一致性检查和覆盖反馈。
4. 在 **覆盖率分析** 页检查追踪矩阵。若有未覆盖或部分覆盖的需求，点击 **覆盖反馈补充**。
5. 在 **报告导出** 页预览报告，下载 Markdown 报告、Excel 工作簿、CSV 用例或 JSON 模型制品。Excel 包含需求、问题、用例和覆盖分析四个工作表。

> [!WARNING]
> 重新分析会重建需求编号，并清空已有的测试场景和用例。如需保留当前结果，请先导出。

## 命令行

只需配置模型和 Python 环境即可处理需求文件。从项目根目录运行以下示例，结果将写入 `backend/result.json`。

```bash
cd backend
uv run reqtestai run ../experiments/datasets/library/requirements.md \
  --preset full --out result.json
```

| `--preset` | 处理方式 |
| --- | --- |
| `full`（默认） | 结构化建模、质量检查、用例生成、一致性检查和覆盖反馈 |
| `v1_direct` | 由 LLM 直接生成用例 |
| `v2_structured` | 结构化建模、用例生成和一致性检查 |
| `v3_structured_quality` | 结构化建模、质量检查、用例生成和一致性检查 |

使用 `--model` 可临时指定模型。省略 `--out` 时，命令将 JSON 写入标准输出。

## 测试

从项目根目录运行单元测试和 API 测试。默认使用 `FakeLLM`，跳过需要真实模型服务的 `live` 测试。

```bash
cd backend
uv run pytest
```

## 实验评估

[实验数据集](experiments/datasets/)包含图书借阅、用户注册、在线购物、课程选课和会议室预约 5 个案例。每个案例都附有原始需求和人工编写的参考需求、测试点及问题。

下表摘自 [2026 年 11 月 14 日的实验汇总](experiments/results/main/summary.md)，各项均为 5 个案例的平均值。生成模型为 `DeepSeek-V4.1-Flash`，裁判模型为 `GLM-5.3-Flash`。

| 指标 | B 组 · 直接生成 | C 组 · 完整流程 |
| --- | ---: | ---: |
| 测试点覆盖率 | 79.52% | 95.10% |
| 测试用例有效率 | 99.50% | 94.53% |
| 重复用例率 | 2.50% | 0.75% |
| 测试设计耗时 | 35.82 秒 | 124.12 秒 |

与直接生成相比，完整流程的测试点覆盖率提高了 15.58 个百分点，平均多用 88.30 秒。裁判模型的判定仍需人工抽查。评估口径和消融实验见[实验说明](docs/experiment.md)。

<details>
<summary>运行对比实验与消融实验</summary>

从根目录执行以下命令。实验将实际调用生成模型和裁判模型，请先确认网关支持所选模型。

```bash
cd backend
uv run python ../experiments/run_experiments.py --judge-model GLM-5.3-Flash
```

结果保存在 `experiments/results/<时间戳>/`。A 组由成员独立编写用例，脚本只读取已有的人工数据，具体要求见[人工实验说明](experiments/manual/README.md)。

</details>

## 项目结构

| 目录 | 内容 |
| --- | --- |
| [`backend/reqtestai/`](backend/reqtestai/) | FastAPI 服务、[需求元模型](backend/reqtestai/metamodel.py)、[处理引擎](backend/reqtestai/engine/)、模型客户端与 SQLAlchemy 数据层 |
| [`backend/tests/`](backend/tests/) | 引擎单元测试、API 测试与模型替身 |
| [`frontend/src/`](frontend/src/) | Vue 3、Vite、Element Plus 和 ECharts 构建的 Web 界面 |
| [`experiments/`](experiments/) | 数据集、人工用例模板、实验脚本和评估结果 |
| [`docs/`](docs/) | [系统设计](docs/design.md)和[实验说明](docs/experiment.md) |
| [`assets/`](assets/) | 项目图标、覆盖率分析截图、流程图及其 draw.io 源文件 |

项目数据默认保存在本地 SQLite 数据库 `data/reqtestai.db`。
