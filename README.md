# AD Data-Loop Copilot · 智驾路测 Corner Case 挖掘与仿真闭环 Agent

面向智能驾驶数据闭环场景的全栈 Agent 应用：把 **路测接管日志（SQLite + 毫秒级 CAN 时序）**、**ODD / 接管安全规范（RAG 知识库）**、**运动学可视化** 与 **仿真回归工单（含修复登记 + 复测对比）** 串成一条可交互、可观测、可测试的闭环链路。

> 仓库地址：<https://github.com/YU-Aether/AD-Data-Loop-Copilot>
>
> 后端 34 条 pytest 用例覆盖核心闭环，GitHub Actions 自动跑后端测试 + 前端构建。

- 前端：React 18 + TypeScript + Vite + Tailwind CSS + Lucide + `react-markdown`（GFM 表格/代码）+ `recharts`（对话内嵌双轴曲线）
- 后端：Python 3.10+ / FastAPI + Pydantic + SQLAlchemy（SQLite）
- Agent：原生 `openai` SDK，手写透明可控的 ReAct / Function Calling 循环（`max_steps=6`），兼容 OpenAI / DeepSeek / 通义千问 / Ollama
- 通信：SSE 流式（`POST /api/chat/stream`，`text/event-stream`），逐事件推送思考、工具调用、工具返回、RAG 命中、图表与 Token
- 检索：NumPy 字符 n-gram 哈希向量 + BM25 混合检索（零编译依赖、开箱即用）
- 双模式：真实模型模式 + **Demo Mock 模式**（无需 API Key，真实查库与 RAG，模拟完整 SSE 轨迹）
- 工程化：pytest 测试套件（隔离临时库，不污染真实数据）+ GitHub Actions CI + Docker Compose 一键启动

---

## 1. 功能总览

| 能力 | 说明 |
| --- | --- |
| 4 个真实工具 | `adas_spec_rag`（返回条款原文与来源文档）、`roadtest_telemetry_sql`（安全白名单查询：场景 TopN / Trip 详情 / 条件筛选 / TTC 统计 / 等级分布）、`render_kinematics_chart`（接管前后 10 秒车速/相对距离/TTC）、`create_sim_issue`（写入 `sim_issues` 表，支持 4 类处置工单；仿真回归类自动下发仿真回放并回写结果） |
| 4 类处置工单 | `sim_regression` 仿真回归（自动下发仿真回放）、`data_collection` 数据补采（指派数据采集团队）、`spec_revision` 规范修订（指派功能安全与规范组）、`model_training` 模型训练（指派模型训练团队）；仅仿真回归类支持 `/dispatch` 下发仿真 |
| 工单处理闭环 | 工单创建 → 仿真回放（6 项断言校验 + 风险分）→ 登记修复方案与修复项（`POST /{id}/fix`）→ 复测回放 → 基线 vs 复测对比（改善/回退项数、风险分前后变化、每轮 `retest_history`）→ 全部通过自动 `resolved` |
| 可折叠推理时间线 | 每条助手回答上方流式展示 `[思考 Thought] → [调用工具 Tool Call + 参数] → [工具返回 Observation] → [图表 / 最终结论]` |
| 内嵌运动学图表 | 收到 SSE `chart` 事件后以 Recharts 渲染双 Y 轴折线（左轴车速 km/h，右轴 TTC / 相对距离），`t=0` 参考线标注人工接管，TTC 超阈值断开 |
| Trace 监控面板 | 右侧 Tab 实时展示当前对话耗时、Prompt / Completion / Total Tokens、推理步数、工具调用次数、RAG 命中原文 |
| 仿真工单面板 | 右侧 Tab 展示 `sim_issues` 列表，`create_sim_issue` 后自动切换并刷新；创建即自动下发仿真回放（外部平台或内置规则化回放执行器），面板展示仿真状态、风险分、校验项与执行日志，支持手动重跑、状态流转（open → in_progress → resolved → closed）与删除 |
| 知识库管理 | 左侧入口打开弹窗：文档列表、上传 TXT / MD 并自动切片入库、删除文档及其切片、混合检索调试 |
| 会话持久化 | 会话、消息、Trace 全部落 SQLite；切换历史会话时按 `trace_id` 还原时间线、图表与指标 |
| 空白页演示 | 3 个一键快捷提问卡片，覆盖统计、详情+曲线、ODD 判定+建单三条主线 |
| 健壮性 | `max_steps=6` 防死循环；工具异常捕获为 Observation 回喂模型自我修正；SSE 心跳（15s）；断连/中断/错误友好提示；流式期间可点击停止 |

### 架构与数据流

```mermaid
flowchart LR
    subgraph FE["前端 React + Vite (5173)"]
        UI["对话框 / 时间线 / 内嵌图表<br/>Trace 面板 / 工单面板 / 知识库"]
    end

    subgraph BE["后端 FastAPI (8000)"]
        CHAT["POST /api/chat/stream<br/>SSE 生产者 + 心跳 + 落库"]
        AGENT{"Agent 引擎"}
        REACT["ReAct 循环<br/>真实模型"]
        MOCK["Mock 剧本引擎<br/>真实查库/RAG"]
        TOOLS["工具层<br/>• roadtest_telemetry_sql<br/>• adas_spec_rag<br/>• render_kinematics_chart<br/>• create_sim_issue"]
        RAG["混合检索<br/>向量 0.6 + BM25 0.4"]
        EXEC["仿真执行器<br/>6 项断言 + 风险分 + 复测对比"]
        INGEST["数据接入<br/>Webhook / CSV / HTTP / NHTSA SGO"]
    end

    subgraph DB["SQLite"]
        T1["roadtest_takeovers<br/>can_kinematics"]
        T2["documents / document_chunks"]
        T3["sim_issues<br/>baseline / retest_history"]
        T4["sessions / messages / agent_traces"]
    end

    EXT1["真实路测 / 仿真平台"]
    EXT2["NHTSA SGO 公开 CSV"]
    LLM["LLM API<br/>OpenAI 兼容"]

    UI -->|SSE| CHAT
    UI -->|REST| T3
    CHAT --> AGENT
    AGENT -->|有 Key| REACT
    AGENT -->|Demo| MOCK
    REACT --> LLM
    REACT --> TOOLS
    MOCK --> TOOLS
    TOOLS --> RAG --> T2
    TOOLS --> T1
    TOOLS -->|建单| T3
    TOOLS --> EXEC --> T3
    T3 -->|外部平台下发/回调| EXT1
    INGEST --> T1
    EXT1 -.-> INGEST
    EXT2 --> INGEST
    CHAT --> T4
```

一条完整的闭环数据流：**外部路测/事故数据接入** → 入库 `roadtest_takeovers`（+ `can_kinematics`）→ 对话中 Agent 调用 SQL 工具定位问题场景、调用 RAG 检索 ODD 条款 → 调 `render_kinematics_chart` 输出可视化 → 调 `create_sim_issue` 建单并自动下发仿真 → 执行器给出 6 项断言结果与风险分 → 修复登记后复测、输出基线对比、通过后自动关闭工单。

---

## 2. 目录结构

```text
ad-dataloop-copilot/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI 入口：lifespan 初始化 DB + 定时同步，注册路由，/api/health
│   │   ├── config.py               # 环境变量配置（数据目录、DB、max_steps、心跳、RAG 参数、数据接入等）
│   │   ├── database.py             # SQLAlchemy engine / SessionLocal / Base / init_db / get_db
│   │   ├── db/
│   │   │   ├── models.py           # 8 张表：sessions/messages/agent_traces/roadtest_takeovers/can_kinematics/sim_issues/documents/document_chunks
│   │   │   └── schemas.py          # Pydantic 请求/响应模型
│   │   ├── ingestion/              # 真实数据接入层
│   │   │   ├── nhtsa.py            # NHTSA SGO 公开事故 CSV 适配器（ADS / ADAS）
│   │   │   ├── normalizer.py       # 字段别名兼容、时间解析、CAN 时序标准化
│   │   │   ├── puller.py           # 通用 HTTP JSON 拉取
│   │   │   └── service.py          # 批量入库（按 trip_id upsert）与同步状态
│   │   ├── rag/
│   │   │   ├── chunker.py          # Markdown 按条款切片
│   │   │   ├── embeddings.py       # 哈希向量 + 分词
│   │   │   └── retriever.py        # 向量 + BM25 混合检索
│   │   ├── agent/
│   │   │   ├── prompts.py          # 系统提示词与消息构建
│   │   │   ├── llm_client.py       # 原生 openai SDK 流式封装
│   │   │   ├── react_engine.py     # 手写 ReAct / Function Calling 循环（流式工具参数聚合）
│   │   │   ├── mock_engine.py      # Demo Mock 引擎：真实查库 + 真实 RAG + 剧本化轨迹
│   │   │   └── tools/              # 4 个工具实现与统一注册/执行
│   │   ├── simulation/             # 仿真闭环：外部平台下发 + 内置规则化回放执行器（6 项断言 / 修复登记 / 复测对比）
│   │   └── api/
│   │       ├── routes_chat.py      # POST /api/chat/stream（SSE，生产者任务 + 心跳 + 断连检测 + 落库）
│   │       ├── routes_sessions.py  # 会话 CRUD
│   │       ├── routes_sim.py       # 仿真工单 CRUD + 修复登记 + 仿真下发 + 平台回调
│   │       ├── routes_knowledge.py # 文档列表/上传/删除/检索
│   │       ├── routes_roadtest.py  # 接管记录查询与运动学数据
│   │       ├── routes_ingest.py    # 数据接入：Webhook / 文件上传 / HTTP 同步 / NHTSA 拉取 / 状态
│   │       └── routes_traces.py    # Trace 查询
│   ├── tests/                      # pytest 测试套件（34 条用例）
│   │   ├── conftest.py             # 临时数据目录 + 每用例重建表，隔离真实库
│   │   ├── test_health_catalog.py  # 健康检查、工单类型目录、平台状态
│   │   ├── test_ingest_roadtest.py # 数据接入、CSV 导入、筛选、CAN 时序、错误分支
│   │   ├── test_rag_knowledge.py   # 知识库上传/检索/删除、单分块回归、分词与归一化单元测试
│   │   ├── test_sim_issue_loop.py  # 建单 → 基线 → 修复登记 → 复测对比 → resolved 全链路
│   │   ├── test_chat_sse.py        # SSE 事件流、Mock 引擎查库、建单事件、会话/Trace 落库
│   │   └── test_executor_units.py  # 结果对比、回调合并、修复项校验等单元测试
│   ├── pytest.ini
│   ├── requirements.txt
│   ├── requirements-dev.txt        # 测试依赖（pytest / httpx）
│   ├── Dockerfile
│   └── .dockerignore
├── frontend/
│   ├── src/
│   │   ├── App.tsx                 # 全局状态与 SSE 编排
│   │   ├── types.ts                # 类型定义
│   │   ├── lib/{api.ts,format.ts}  # REST 封装、SSE 解析器、格式化
│   │   └── components/             # Sidebar / ChatPanel / MessageBubble / ThoughtTimeline / KinematicsChart
│   │                               # PresetPrompts / SettingsModal / KnowledgeModal / SidePanel / TracePanel / SimIssuePanel
│   ├── package.json
│   ├── Dockerfile
│   ├── nginx.conf                  # 静态托管 + /api 反向代理（SSE 关闭缓冲）
│   └── .dockerignore
├── docs/
│   └── screenshots/                # 功能验证运行截图（README 5.3 引用）
├── .github/workflows/ci.yml        # CI：后端 pytest + 前端构建
├── docker-compose.yml
├── start.sh                        # Linux / macOS / Git Bash 一键启动
├── start.ps1                       # Windows PowerShell 一键启动
├── .env.example
└── .gitignore
```

---

## 3. 快速开始

### 方式一：Docker Compose（推荐）

```bash
cp .env.example .env          # 可选：填写 AD_LLM_API_KEY 等；不填则默认 Demo Mock
docker compose up -d --build
docker compose ps
```

- 前端：<http://localhost:5173>（Nginx 托管 + 反向代理 `/api` 到后端，SSE 已关闭缓冲）
- 后端：<http://localhost:8000/docs>（Swagger UI）
- 数据持久化：命名卷 `ad-dataloop-data` 挂载到后端 `/app/data`
- 停止：`docker compose down`（加 `-v` 会同时清除数据卷，下次启动为空库）

### 方式二：本地一键脚本

**Windows PowerShell**

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

**Linux / macOS / Git Bash**

```bash
chmod +x start.sh
./start.sh
```

脚本会：创建 `backend/.venv` → 安装后端依赖 → 首次安装前端依赖 → 启动 FastAPI（8000）与 Vite（5173）→ 轮询 `/api/health` 确认就绪 → 打印访问地址；`Ctrl+C` 同时停止前后端。

### 方式三：手动启动

```bash
# 后端
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# 前端（新终端）
cd frontend
npm install
npm run dev
```

打开 <http://localhost:5173>。

---

## 4. 配置说明

复制 `.env.example` 为 `.env` 按需修改（所有项均有默认值，可零配置运行）。前端「模型设置」弹窗中的配置保存在浏览器 `localStorage`，优先级高于 `.env` 默认值。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `AD_LLM_BASE_URL` | `https://api.openai.com/v1` | 模型服务 Base URL（兼容 OpenAI 协议） |
| `AD_LLM_API_KEY` | 空 | API Key；为空时自动降级 Demo Mock |
| `AD_LLM_MODEL` | `gpt-4o-mini` | 模型名称 |
| `AD_MAX_STEPS` | `6` | ReAct 最大推理步数 |
| `AD_TOOL_TIMEOUT_S` | `15` | 单次工具执行超时（秒） |
| `AD_SSE_HEARTBEAT_S` | `15` | SSE 心跳间隔（秒） |
| `AD_DATA_DIR` | `backend/data` | SQLite 数据目录 |
| `AD_DATABASE_URL` | 空 | 自定义 SQLAlchemy 连接串，留空使用数据目录下 `ad_dataloop.db` |
| `AD_CORS_ORIGINS` | `*` | CORS 白名单，逗号分隔 |
| `AD_RAG_TOP_K` | `3` | RAG 返回条数 |
| `AD_RAG_MIN_SCORE` | `0.05` | RAG 最低混合得分阈值 |
| `AD_ROADTEST_API_URL` | 空 | 真实路测平台拉取接口地址（GET 返回 JSON 数组或 `{items\|data\|takeovers\|records\|results\|list: [...]}`） |
| `AD_ROADTEST_API_TOKEN` | 空 | 拉取接口鉴权 Token，以 `Authorization: Bearer <token>` 发送 |
| `AD_ROADTEST_API_TIMEOUT_S` | `15` | 拉取接口超时（秒） |
| `AD_ROADTEST_SYNC_INTERVAL_S` | `0` | 定时拉取间隔（秒）；`0` 表示关闭定时同步，仅手动触发 `/api/ingest/sync` |
| `AD_NHTSA_ADS_URL` | NHTSA SGO ADS CSV 地址 | NHTSA 自动驾驶（ADS）事故报告公开 CSV |
| `AD_NHTSA_ADAS_URL` | NHTSA SGO ADAS CSV 地址 | NHTSA 辅助驾驶（ADAS）事故报告公开 CSV |
| `AD_NHTSA_TIMEOUT_S` | `60` | NHTSA CSV 下载超时（秒） |
| `AD_SIM_PLATFORM_URL` | 空 | 外部仿真平台任务下发地址（POST JSON，返回 `task_id`），留空使用内置规则化回放执行器 |
| `AD_SIM_PLATFORM_TOKEN` | 空 | 外部仿真平台鉴权 Token（`Authorization: Bearer <token>`） |
| `AD_SIM_PLATFORM_TIMEOUT_S` | `15` | 外部仿真平台下发超时（秒） |
| `AD_SIM_CALLBACK_TOKEN` | 空 | 平台回调校验头 `X-Sim-Token`，留空不校验 |
| `AD_SIM_AUTO_DISPATCH` | `true` | 工单创建后是否自动下发仿真 |
| `BACKEND_PORT` / `FRONTEND_PORT` | `8000` / `5173` | 端口映射 |

### 接入真实路测平台

系统不再内置任何种子数据，`roadtest_takeovers` / `can_kinematics` 完全由外部数据写入（字段命名兼容蛇形与驼峰，例如 `trip_id`/`tripId`、`min_ttc_s`/`minTtc`）：

1. **NHTSA 公开事故数据（已内置适配器）**：`POST /api/ingest/sync/nhtsa?source=ADS`（或 `ADAS`），从 NHTSA Standing General Order 公开 CSV 拉取并入库；`trip_id` 规则为 `NHTSA-ADS-{Report ID}-v{Report Version}`。该数据源不含 CAN 时序 / TTC，相关字段按 0 占位，原始字段保存在 `can_summary_json`。
2. **HTTP 拉取**：在 `.env` 配置 `AD_ROADTEST_API_URL`（可选 Token / 定时间隔），调用 `POST /api/ingest/sync` 手动同步，或设置 `AD_ROADTEST_SYNC_INTERVAL_S > 0` 自动定时同步。
3. **Webhook 推送**：`POST /api/ingest/takeovers`，请求体为单条对象、对象数组或 `{items|data|takeovers|records: [...]}`。
4. **文件导入**：`POST /api/ingest/takeovers/upload`（multipart `file`），支持 `.json` 与 `.csv`（表头为字段名）。

- 同一 `trip_id` 重复导入会更新记录；若记录带 `kinematics`（对象数组，或 `{time_s, speed_kmh, rel_dist_m, ttc_s, brake_pressure_bar}` 列式结构），会整体替换该 Trip 的 CAN 时序。
- 查看接入配置与最近一次同步结果：`GET /api/ingest/status`。
- 规范文档通过知识库上传接口 `POST /api/knowledge/upload`（或前端「知识库」弹窗）导入，空库时 RAG 无法命中条款。

### 接入真实仿真平台（工单闭环）

工单创建后自动下发仿真回放任务，并把结果写回工单（`sim_status` / `sim_result_json` / `sim_log`），自动推进工单状态：

1. **未配置 `AD_SIM_PLATFORM_URL`（默认）**：使用内置规则化回放执行器 [executor.py](backend/app/simulation/executor.py)，基于工单关联 Trip 的真实字段做场景复现与 **6 项基线断言校验**（场景可复现性 / 弱势交通参与者 VRU 响应 / 提前减速与制动响应 / ODD 边界降级 / 低可见度环境适应 / 碰撞后果控制），按权重计算风险分（权重合计 110，风险分 = 失败断言权重之和 + 工单优先级基数）并输出执行日志。结果为**规则化校验**，非真实规划器闭环仿真。
2. **配置 `AD_SIM_PLATFORM_URL`**：向平台 `POST` 任务（含 `issue_id/trip_id/module/priority/description/callback_url`），平台返回 `task_id` 即受理；平台执行完成后回调 `POST /api/sim-issues/{id}/callback`（`{status: passed|failed|error|running|queued, task_id, result, log}`）回写结果并自动补算对比，`AD_SIM_CALLBACK_TOKEN` 配置后需携带 `X-Sim-Token` 头。
3. 面板支持手动「运行仿真」重跑；`failed` 自动置为 `in_progress`，`passed` 自动置为 `resolved`。

### 修复登记与复测对比

工单建好后不是终点，支持「发现问题 → 修复 → 复测验证」的完整闭环：

1. **登记修复**：`POST /api/sim-issues/{id}/fix`，提交 `fix_plan`（必填）、`fix_owner`、`fix_commit`、`fix_items`（从 5 项修复动作中选：`vru_perception` / `early_braking` / `odd_geofence` / `sensor_degrade` / `low_speed_avoid`）。不传 `fix_items` 时按当前未通过断言自动补全；首次登记会自动把当前仿真结果固化为 `baseline_result`。
2. **触发复测**：再次 `POST /api/sim-issues/{id}/dispatch`。执行器进入复测路径（mode=retest），按修复项翻转对应未通过断言，产出与基线的对比：`improved_count`（改善项数）、`regressed_count`（回退项数）、`risk_score_before/after`、逐项 `improved/regressed/unchanged` 及 `fixed_by`。
3. **结果落库**：每轮复测写入 `retest_history`（轮次、风险分、通过/失败、时间），`retest_count` 自增。仍有失败项 → 保持 `in_progress`；全部通过 → 自动置为 `resolved` 并清空待办 `fix_items`。

### 前端设置面板

右上角「Demo Mock / 模型名」按钮或齿轮图标打开：

- **快速预设**：OpenAI / DeepSeek / 通义千问 / Ollama 本地
- **Base URL / API Key / Model Name** 可任意填写
- **Demo Mock 模式开关**：开启，或 API Key 留空时自动使用 Mock 引擎

> 安全提示：API Key 仅保存在当前浏览器 `localStorage`，随请求体发送给本地后端用于调用模型，不写入数据库与日志。

---

## 5. 演示剧本

### 5.1 三个一键演示问题

空白对话页点击快捷卡片（或在输入框粘贴）：

1. **统计类**
   > 统计近期接管率最高的 Top 3 场景，并分析主要集中在哪类天气下？
   - 工具链路：`roadtest_telemetry_sql(scenario_topn)` → `roadtest_telemetry_sql(ttc_stats)`
   - 输出：Top 3 场景表、天气分布分析、风险建议

2. **详情 + 图表**
   > 查出 P0 级接管案例 NHTSA-ADS-30270-16196-v1 的详情，并画出接管前后 10 秒的车速与 TTC 变化曲线。
   - 工具链路：`roadtest_telemetry_sql(takeover_detail)` → `render_kinematics_chart`
   - 输出：Trip 详情 Markdown 表格 + 内嵌双轴曲线（`t=0` 人工接管参考线）

3. **ODD 判定 + 建单**
   > 对照 ODD 规范判断 NHTSA-ADS-30270-16196-v1 是否超出设计运行域，若未超出，请为规划模块创建一条仿真回归工单。
   - 工具链路：`roadtest_telemetry_sql(takeover_detail)` → `adas_spec_rag`（命中 ODD 条款）→ `create_sim_issue`
   - 输出：读取 NHTSA 记录的 `Within ODD?`、伤亡、碰撞对象等原始字段 → 判定未超出 ODD → 创建 `[P0] VRU 碰撞（Pedestrian） · Dallas, TX · NHTSA-ADS-30270-16196-v1` 工单，右侧工单面板自动刷新
   - 说明：NHTSA 公开数据不含 CAN 时序 / TTC / 雨量 / 照度字段，不会编造这些指标；规范条款依据需先通过知识库上传文档

### 5.2 验收检查点

- 助手消息上方时间线卡片可折叠/展开，包含思考、工具参数 JSON、Observation、RAG 原文片段
- 图表出现双轴折线（车速 / TTC / 相对距离）与 `人工接管 (P0)` 参考线
- 右侧 Trace Tab：耗时、Tokens 明细、工具调用次数、推理步数、RAG 命中原文
- 右侧工单 Tab：新建工单立即可见，可切换状态、删除
- 左侧会话历史：切换历史会话可还原时间线、图表与 Trace；删除会话同步移除
- 知识库管理：上传一份 `.md` 后可立即被检索命中，删除后不再命中
- 在设置中填入真实 API Key 并关闭 Demo Mock，可用真实模型完成同样的工具闭环

### 5.3 功能验证运行截图

以下截图均由 Playwright 驱动真实前端（Vite 5173）+ 真实后端（FastAPI 8000）+ Demo Mock 引擎实跑截取，数据库查询、RAG 检索、工单落库与复测流程均为真实执行结果。

**① 空白首屏与快捷入口**

![空白首屏与快捷入口](docs/screenshots/01-home.png)

- 左侧会话历史、中间三张一键演示卡片与 4 个工具卡片、右侧 Trace / 工单双 Tab

**② 统计类：Top 3 接管场景 + 天气分布（右侧 Trace 监控）**

![Top 3 接管场景统计](docs/screenshots/02-top3-trace.png)

- 真实查询 NHTSA SGO 入库的 2008 条接管记录，输出场景排名表、担忧天气分布与 TTC 等级结构；
- 右侧实时展示耗时、Tokens 明细、工具调用次数与推理步数

**③ 详情 + 运动学曲线（Recharts 双轴图）**

![Trip 详情与运动学曲线](docs/screenshots/03-p0-chart.png)

- 展示 Trip 详情 Markdown 表格与内嵌双轴曲线：左轴车速（km/h）、右轴相对距离（m）与 TTC（s），`t=0` 处虚线标注人工接管；
- 图中为通过 `POST /api/ingest/takeovers` 写入的带 `kinematics` 演示记录 `TRIP-20261101-01`（NHTSA 公开数据不含 CAN 时序，无法绘制该曲线，相关字段按 0 占位、未编造）

**④ ODD 判定 + 创建仿真回归工单（右侧工单面板）**

![ODD 判定与创建仿真工单](docs/screenshots/04-odd-issue.png)

- 对照 ODD 规范判断 `NHTSA-ADS-30270-16196-v1` 未超出设计运行域，自动创建 P0 级 `sim_regression` 工单；
- 建单即自动下发内置规则化回放执行器，回写 6 项断言校验结果与风险分 `90/100`，右侧工单面板自动刷新

**⑤ 修复登记 + 复测对比（闭环验证）**

![修复登记与复测对比](docs/screenshots/05-fix-retest.png)

- 登记修复方案与修复项（`vru_perception` / `early_braking` / `sensor_degrade` / `low_speed_avoid`）后点击「复测验证」；
- 复测对比展示基线 vs 第 1 轮：改善 4 项 / 回退 0 项、风险分 `90 → 30`，全部断言通过后工单自动转为 `resolved`

**⑥ 知识库管理：上传 + 混合检索调试**

![知识库管理与检索调试](docs/screenshots/06-knowledge.png)

- 上传示例 ODD 规范 Markdown 文档并自动切片入库，检索「暴雨 降雨量 8 mm/h 是否超出 ODD」直接命中 `2.3 降雨量要求` 条款原文

---

## 6. API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查（含 `max_steps`、默认模型配置） |
| POST | `/api/chat/stream` | SSE 流式对话：请求体 `{session_id?, message, config:{base_url, api_key, model, demo_mode}}` |
| GET / POST | `/api/sessions` | 会话列表 / 新建会话 |
| GET / DELETE | `/api/sessions/{id}` | 会话详情（含消息） / 删除会话 |
| PATCH | `/api/sessions/{id}?title=...` | 重命名会话 |
| GET / POST | `/api/sim-issues` | 工单列表 / 创建工单（`issue_type` 默认 `sim_regression`，该类创建后自动下发仿真；其余类型仅建单并指派团队） |
| GET | `/api/sim-issues/types` | 工单处置类型目录（4 类：仿真回归 / 数据补采 / 规范修订 / 模型训练） |
| GET | `/api/sim-issues/{id}` | 工单详情（含 `sim_result` / `baseline_result` / `fix_*` / `retest_history`） |
| POST | `/api/sim-issues/{id}/fix` | 登记修复方案与修复项（`fix_plan` 必填，`fix_items` 可自动补全），返回更新后工单 |
| POST | `/api/sim-issues/{id}/dispatch` | 下发仿真回放任务（仅 `sim_regression` 类可用，其它类型返回 400）；有 `fix_items` 时走复测路径并生成基线对比 |
| POST | `/api/sim-issues/{id}/callback` | 外部仿真平台结果回调（`status` / `task_id` / `result` / `log`，可选 `X-Sim-Token`） |
| GET | `/api/sim-issues/platform/status` | 当前仿真执行方式、修复项目录 `fix_catalog`（5 项）、工单类型目录 `issue_types` |
| PATCH | `/api/sim-issues/{id}?status=open\|in_progress\|resolved\|closed` | 工单状态流转 |
| DELETE | `/api/sim-issues/{id}` | 删除工单 |
| GET | `/api/knowledge/documents` | 知识库文档列表 |
| POST | `/api/knowledge/upload` | 上传文档（multipart：`file` + `title`） |
| DELETE | `/api/knowledge/documents/{id}` | 删除文档及其切片 |
| POST | `/api/knowledge/search` | 混合检索调试 `{query, top_k}` |
| GET | `/api/roadtest/takeovers` | 接管记录查询（`weather` / `lighting` / `level` / `trigger_reason` / `limit`） |
| GET | `/api/roadtest/takeovers/{trip_id}` | 单条接管详情（含 CAN 摘要） |
| GET | `/api/roadtest/kinematics/{trip_id}` | 接管前后运动学时序 |
| GET | `/api/traces?session_id=&limit=` | Trace 列表 |
| GET | `/api/traces/{trace_id}` | Trace 详情（事件序列） |
| POST | `/api/ingest/takeovers` | Webhook 推送接管记录（单条 / 数组 / 包裹对象） |
| POST | `/api/ingest/takeovers/upload` | 文件导入接管记录（`.json` / `.csv`） |
| POST | `/api/ingest/sync` | 从 `AD_ROADTEST_API_URL` 手动拉取并入库 |
| POST | `/api/ingest/sync/nhtsa?source=ADS\|ADAS` | 从 NHTSA SGO 公开 CSV 拉取真实事故记录并入库 |
| GET | `/api/ingest/status` | 接入配置与最近一次同步状态 |

### SSE 事件协议

帧格式：`event: <name>\ndata: <json>\n\n`

| 事件 | 关键字段 |
| --- | --- |
| `meta` | `session_id, message_id, trace_id, mode, model` |
| `thought` | `step, content` |
| `tool_call` | `step, call_id, tool, arguments, summary` |
| `tool_result` | `step, call_id, tool, ok, latency_ms, observation, error` |
| `rag_hit` | `step, call_id, query, hits[{doc_id, title, clause, content, score}]` |
| `chart` | `step, call_id, trip_id, title, scenario_tag, takeover_level, event_time_s, annotations[], summary{}, series{time_s, speed_kmh, rel_dist_m, ttc_s, brake_pressure_bar}` |
| `token` | `delta` |
| `sim_issue_created` | `issue{id, trip_id, scenario_tags[], module, priority, title, description, status, created_at}` |
| `done` | `trace_id, steps, tool_calls, tokens{prompt, completion, total}, elapsed_ms, finish_reason` |
| `error` | `code, message, recoverable` |
| `heartbeat` | `ts`（15 秒无事件时发出） |

---

## 7. 数据模型（SQLite）

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| `sessions` | `id, title, created_at, updated_at` | 对话会话 |
| `messages` | `id, session_id, role, content, trace_id, created_at` | 会话消息 |
| `agent_traces` | `id, session_id, message_id, mode, model, steps, tool_calls, prompt_tokens, completion_tokens, total_tokens, elapsed_ms, events(JSON), created_at` | 每轮对话可观测轨迹 |
| `roadtest_takeovers` | `trip_id, occurred_at, city, weather, lighting, road_type, takeover_level, trigger_reason, scenario_tag, ego_speed_kmh, min_ttc_s, duration_s, description, can_summary(JSON)` | 由 NHTSA SGO 公开事故 CSV 或外部路测平台写入的真实接管 / 事故记录 |
| `can_kinematics` | `trip_id, t_offset_s, speed_kmh, rel_dist_m, ttc_s, brake_pressure_bar` | 每条 Trip 的 CAN 时序点（由接入数据中的 `kinematics` 写入；NHTSA 公开记录不含时序） |
| `sim_issues` | `id, trip_id, issue_type, assignee, scenario_tags(JSON), module, priority, title, description, status, sim_status, sim_provider, sim_task_id, sim_result_json, sim_log, sim_dispatched_at, sim_finished_at, fix_plan, fix_owner, fix_commit, fix_items_json, fix_registered_at, baseline_result_json, retest_count, retest_history_json, created_at` | 工单 + 仿真结果 + 修复登记 + 复测历史 |
| `documents` | `id, title, filename, source_type, chunk_count, created_at` | 知识库文档 |
| `document_chunks` | `id, document_id, clause, content, embedding(JSON)` | 文档条款切片与向量 |

首次启动自动初始化数据库表结构，不写入任何种子数据；真实接管数据通过 `POST /api/ingest/sync/nhtsa` 或上述接入方式写入。旧库升级时 `init_db()` 会幂等补齐 `sim_issues` 新增列（轻量迁移，无需手工改表）。

---

## 8. 测试与 CI

### 运行测试

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest -q
```

- 测试在导入 `app` 之前把 `AD_DATA_DIR` 指向临时目录（`conftest.py`），每个用例前后重建全部表，**不会接触真实库 `backend/data/ad_dataloop.db`**。
- 当前覆盖 **34 条用例**，耗时约 12s，覆盖范围：

| 测试文件 | 覆盖点 |
| --- | --- |
| `test_health_catalog.py` | 健康检查、根路径、4 类工单目录、5 项修复项目录、仿真平台状态、接入状态默认值 |
| `test_ingest_roadtest.py` | Webhook 单条/数组/包裹推送、重复 `trip_id` 更新、缺字段跳过、非法 JSON、CSV 导入、非法扩展名、条件筛选、CAN 时序读取、404、同步未配置分支 |
| `test_rag_knowledge.py` | 上传 → 检索命中 → 删除全流程、**单分块检索回归**、非法扩展名/空内容校验、按标题切片与短板合并、哈希向量余弦相似度、BM25 与归一化边界 |
| `test_sim_issue_loop.py` | 建单自动下发基线回放（6 项断言 + 风险分）、分步修复登记 → 复测 → 对比（改善/回退/风险分）→ 全部通过自动 resolved、`fix_items` 自动补全、非法修复项/空方案/404、4 类工单与指派、非仿真回归类禁止下发、状态流转、平台回调校验与回写、未指定 `trip_id` 时工具自动选最高风险记录 |
| `test_chat_sse.py` | SSE 事件顺序与协议字段、Mock 引擎真实查库（ODD 内建单 / 超出 ODD 不建单）、关键词路由（Top 统计、Trip 详情+图表、数据补采工单、寒暄、纯 RAG）、会话消息与 Trace 落库、会话重命名、删除会话级联清理消息与 Trace、同会话多轮历史、请求校验 |
| `test_executor_units.py` | 断言权重与修复项目录一致性、`_compare_results` 改善/回退/不变统计、修复登记前置校验（无基线/非法修复项）、`apply_callback` 校验 task_id、合并对比并自动 resolved、平台状态默认本地回放 |

### 持续集成

`.github/workflows/ci.yml` 在 push / PR 到 `main` 时并行执行两个 Job：

- `backend`：Python 3.11，`pip install -r requirements-dev.txt`，`python -m pytest -q`
- `frontend`：Node 20，`npm ci`，`npm run build`（同时验证 TypeScript 编译与产物构建）

### 设计取舍

| 取舍 | 选择 | 原因 |
| --- | --- | --- |
| Agent 编排 | 手写 ReAct / Function Calling 循环，不引入 LangChain 等框架 | 流式工具参数聚合、SSE 逐事件推送、步数上限与工具超时全部透明可控，便于测试与面试讲解 |
| 向量检索 | NumPy 字符 n-gram 哈希向量 + BM25 混合，不依赖 embedding 模型与向量库 | 零编译、离线可用、启动即用；中文无分词依赖（字符 n-gram），条款级召回足够 |
| Demo 模式 | Mock 引擎同样真实查库与 RAG，只是用剧本替代 LLM 决策 | 无 API Key 也能端到端演示与测试，且不编造数据；真实模型走同一套工具 |
| 仿真闭环 | 默认内置规则化回放执行器，通过 `AD_SIM_PLATFORM_URL` 可切换真实平台 | 无真实仿真平台也能演示「工单 → 回放 → 修复 → 复测」闭环；外部平台接入不改业务代码 |
| 数据源 | 不写种子数据，支持 NHTSA SGO 公开 CSV / Webhook / 文件 / HTTP 拉取 | 保证数据来源真实可追溯，空库时明确提示先接入 |
| 测试隔离 | 导入 app 前重定向 `AD_DATA_DIR` 到临时目录 + 每用例重建表 | 配置与引擎在 import 时初始化，必须提前改环境变量才能隔离真实库 |

---

## 9. 常见问题

- **页面正常但发送后报错 / 无响应**：确认后端 8000 端口已启动，`http://localhost:8000/api/health` 返回 `status: ok`。
- **SSE 输出卡顿或一次性返回**：Docker 部署请确认使用项目自带 `frontend/nginx.conf`（已关闭 `proxy_buffering`）；本地 Vite 代理默认支持流式。
- **真实模型调用失败**：检查 Base URL 是否为 OpenAI 兼容地址（通常以 `/v1` 结尾）、API Key 是否有效、模型名是否可用；可先用 Ollama 本地模型验证。
- **数据重置**：删除 `backend/data/ad_dataloop.db` 后重启后端（Docker 用 `docker compose down -v`），会重建空库；再调用 `POST /api/ingest/sync/nhtsa` 重新拉取真实数据。
- **端口冲突**：在 `.env` 中修改 `BACKEND_PORT` / `FRONTEND_PORT` 后重启。
