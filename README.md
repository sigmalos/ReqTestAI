# ReqTestAI

> 基于大语言模型的需求理解与自动化测试用例生成工具
> 《模型驱动的软件开发》课程项目

ReqTestAI 不是把需求直接丢给 LLM“一步生成”测试用例，而是借鉴模型驱动工程（MDE）的思想，以**结构化需求模型**作为需求理解与测试生成之间的中间表示，构建分阶段、可校验、可追踪的处理流程：

```
自然语言需求 ─▶ 需求理解 ─▶ 结构化需求模型 ─▶ 质量检查 ─▶ 测试场景 ─▶ 测试用例 ─▶ 一致性检查
                    ▲              │                │                                    │
                    └── 需求澄清回路 ┘  （确定性推导设计建议：边界值/等价类/决策表）           ▼
                                                     测试补充 ◀── 覆盖反馈回路 ◀── 覆盖分析
```

## 功能

| 模块 | 说明 |
| --- | --- |
| 需求导入 | Web 中直接输入、上传 TXT / Markdown，或一键导入 5 个示例需求 |
| 需求理解 | LLM 将需求拆分为原子需求条目，抽取前置条件、输入参数（含取值范围）、业务规则、约束、预期行为、异常处理、依赖关系；每项信息标注 **原文明确 / 模型推断 / 待确认**；核验 `source_text` 是否真实来自原文 |
| 质量检查 | 规则检查（模糊词、待确认条目、可测试性、数值冲突）+ LLM 检查，覆盖完整性、明确性、一致性、可测试性四个维度，并给出澄清问题；用户答复后可“带澄清重新分析” |
| 测试设计 | 由需求模型**确定性推导**边界值、等价类、约简决策表与应覆盖的场景类型，作为“测试设计建议”交给 LLM 落实 |
| 用例生成 | 三阶段 Prompt：需求 → 场景（正常/边界/异常/业务规则/组合）→ 标准用例 → 一致性检查与遗漏补充；相似度去重；不确定的预期结果标记“待确认” |
| 覆盖分析 | 需求与用例多对多追踪；需求条目覆盖率 + 场景类型覆盖率；追踪矩阵；对未覆盖 / 部分覆盖需求迭代补充 |
| 变更影响 | 修改需求后，关联用例自动标记为“待复核”；支持只重新生成指定需求的用例 |
| 结果导出 | Markdown 报告、Excel（四个工作表）、CSV、JSON 模型制品 |
| 实验评估 | 对比实验（A 人工 / B 直接生成 / C 本工具）与消融实验，LLM 裁判按统一参考口径评估 |

结构化输出由 Pydantic / JSON Schema 校验；校验失败时把错误回填给模型进行最多 *k* 次修正，仍失败的结果标记为待人工处理。

## 技术栈

| 层 | 技术 |
| --- | --- |
| 前端 | Vue 3 · Vite · Element Plus · ECharts |
| 后端 | Python 3.11+ · FastAPI · Pydantic v2 · SQLAlchemy 2 · SQLite |
| LLM | 任意 OpenAI 兼容网关（DeepSeek / Qwen / GLM / Kimi 等），默认 `DeepSeek-V4.1-Flash` |

## 快速开始

### 1. 配置模型

在项目根目录创建 `.env`（参考 `.env.example`）：

```ini
MODEL_BASE_URL=https://your-gateway.example.com   # 末尾 /v1 可省略
MODEL_API_KEY=sk-xxxx
MODEL_NAME=DeepSeek-V4.1-Flash                    # 开发测试建议使用 flash 模型
LLM_THINKING=false                                # 关闭深度思考，显著节省 token
```

### 2. 启动

```bash
# 后端（需要 uv）
cd backend
uv sync
uv run reqtestai serve            # http://127.0.0.1:8000 ，API 文档 /docs

# 前端开发模式（另开终端）
cd frontend
npm install
npm run dev                       # http://localhost:5173 ，/api 自动代理到 8000
```

生产模式：执行 `npm run build` 后，后端会直接托管 `frontend/dist`，只需访问 `http://127.0.0.1:8000`。

### 3. 使用流程

1. **项目** → 新建项目（输入 / 上传 / 示例需求）
2. **需求分析** → 开始需求分析，查看结构化需求与质量问题；填写澄清答复后“带澄清重新分析”；确认或排除需求
3. **测试用例** → 生成测试用例（可选是否结合质量问题、一致性检查、覆盖反馈），查看、筛选、编辑用例与测试场景
4. **覆盖率分析** → 查看覆盖率、场景类型分布与追踪矩阵，一键对未覆盖需求补充用例
5. **报告导出** → 导出 Markdown / Excel / CSV / JSON

### 命令行

```bash
cd backend
uv run reqtestai run ../experiments/datasets/library/requirements.md --preset full --out result.json
# --preset 可选 full / v1_direct / v2_structured / v3_structured_quality
```

## 测试

```bash
cd backend
uv run pytest            # 22 个单元 / 接口测试，使用 FakeLLM，不消耗 token
```

## 实验

```bash
cd backend
uv run python ../experiments/run_experiments.py --judge-model GLM-5.3-Flash
```

5 个案例（图书借阅、用户注册、在线购物、课程选课、会议室预约）均附带人工编制的参考需求、参考测试点与参考问题。实验设计、指标定义与最新结果见 [docs/experiment.md](docs/experiment.md) 和 `experiments/results/main/summary.md`。实验组 A（人工设计）需由小组成员手工完成，见 `experiments/manual/README.md`。

## 目录结构

```
ReqTestAI/
├── backend/
│   ├── reqtestai/
│   │   ├── metamodel.py        # 结构化需求元模型（核心制品）
│   │   ├── llm/                # OpenAI 兼容客户端、结构化输出修正回路、分任务 Prompt
│   │   ├── engine/             # 与存储无关的处理引擎：分析、质量检查、测试设计、生成、去重、覆盖、流水线
│   │   ├── services/           # 持久化、交互式工作流、后台任务、报告导出
│   │   ├── api/                # RESTful 接口
│   │   ├── db/                 # SQLAlchemy 实体
│   │   ├── evaluation.py       # 实验评估（LLM 裁判）
│   │   └── main.py / cli.py
│   └── tests/
├── frontend/                   # Vue 3 前端
├── experiments/
│   ├── datasets/               # 5 个案例：requirements.md + reference.json
│   ├── manual/                 # 实验组 A 人工用例模板
│   ├── results/                # 实验结果
│   └── run_experiments.py
└── docs/                       # 设计文档
```

## 文档

- [系统设计](docs/design.md)：架构、元模型、流水线、数据库、接口
- [实验说明与结果](docs/experiment.md)

## 小组成员

李炎佳 · 谌卓凡 · 徐一凯　　指导教师：姜宇
