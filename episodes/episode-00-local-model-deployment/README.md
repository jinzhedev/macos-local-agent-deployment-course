# Episode 00：把私有 Agent 跑稳，而不是再造运行时

这一集只做部署操作：分别把 Agent Server / LangGraph 和 Dify 两个私有 Agent 跑起来，使用同一业务契约与 DeepSeek 模型参数，跑通审批和重启恢复。涉及的概念只解释到足以完成操作；完整状态机、队列、SRE 和发布工程放在 Agent 生产工程师系列。

本集不再把自建 FastAPI Web UI、运行列表、通用 Webhook、健康检查和调度器当作主线。理解一个运行时，不等于重新实现它。

## 本集完成条件

- 能画清 Agent Server、LangGraph 业务图、Chat UI、Inbox、Phoenix、Ollama、本地模型和 DeepSeek 的关系。
- 能启动 Agent Server，并用 `/ok`、Assistant 搜索和一次真实 Run 分层检查。
- 能让 DeepSeek 处理公开合成资料，Run 停在 `review_brief`，批准后继续完成。
- 能说明哪些工作适合 Cron，哪些工作才值得接 Webhook。
- 能创建带 `Asia/Shanghai` 时区的禁用 Cron，检查无误后启用或删除。
- 能停止并重启 Agent Server，再查询原 Thread/checkpoint 并继续审批。
- 能独立启动 Dify，导入 Code + DeepSeek 工作流，让 Run 停在 Human Input，并使用 `selected_item_ids` 处理条目子集。
- 能停止并恢复 Dify，查询原 Workflow Run 与 Human Input，而不是创建新 Run 冒充恢复。
- 能说明 `langgraph dev`、`langgraph up`、standalone Agent Server 与 Dify 的使用边界。
- 能说明课程为何保留两条实现，同时为一个真实任务选择唯一状态所有者。

完整部署决策见 [本地部署方案](../../LOCAL-DEPLOYMENT-PLAN.md)，组件关系见 [架构说明](ARCHITECTURE.md)。

## 课程结构（约 60 分钟）

| 时间        | 内容                            | 现场动作                                 | 可检查产出                    |
| ----------- | ------------------------------- | ---------------------------------------- | ----------------------------- |
| 00:00–06:00 | 六层架构与所有权                | 标出运行时状态、业务数据、模型与进程     | 一张状态所有权图              |
| 06:00–11:00 | 复用什么、自己写什么            | 删除“自建通用运行时”清单                 | 保留/复用边界表               |
| 11:00–20:00 | Agent Server / LangGraph 基线   | 启动、检查 `/ok`、创建 DeepSeek Run      | Thread、Run、interrupt、结果  |
| 20:00–28:00 | Chat UI、Inbox、Studio、Phoenix | 逐个连接同一 Agent Server                | 四个界面的职责                |
| 28:00–40:00 | Dify Code + DeepSeek            | 导入 DSL、运行到 Human Input、筛选条目   | Workflow Run、节点输出、审批  |
| 40:00–47:00 | Cron、Trigger 与 Webhook        | 比较两边触发方式，判断 domain route      | 时区、触发与幂等边界          |
| 47:00–56:00 | 两边分别重启恢复                | 查询原 checkpoint 与原 Human Input       | 两份独立恢复证据              |
| 56:00–60:00 | 任务级状态选择与停止线          | 比较许可、资源与持久化                   | 适用边界和未测项              |

## 1. 认识当前架构

```text
共同：公开合成输入 + Brief/Approval contract + DeepSeek 参数

A. Chat UI / Inbox → Agent Server → LangGraph → 业务 SQLite → Phoenix
B. Dify Web App    → Dify Workflow → Dify Postgres / Redis / Run History

A、B 各自创建 Run、保存暂停位置和审批记录；不相互继续同一任务。
```

Agent Server 保存 A 路线的通用运行状态；业务 SQLite 保存 A 路线的来源、候选、审批结果和 outbox。Dify 保存 B 路线的 Workflow Run 与 Human Input。不要把任一条路线的“当前跑到哪个节点”复制到另一边。

## 2. 手动启动 Agent Server

环境要求：Apple Silicon Mac、Python 3.12、`uv`。先确认 `.env` 只包含当前 Provider 配置，权限为 600，录屏时不要打开它。

```bash
uv sync --frozen --extra agent-server --extra dev
uv run langgraph dev --no-browser --host 127.0.0.1 --port 2024
```

另开终端检查：

```bash
curl -fsS http://127.0.0.1:2024/ok
curl -fsS http://127.0.0.1:2024/assistants/search \
  -H 'content-type: application/json' \
  -d '{"limit": 10}'
```

看到 `{"ok":true}` 只说明进程回应。搜索结果里出现 `local_secretary` 才说明图已加载；创建一次 Run 并到达审批中断，才说明业务链可用。

公开合成 smoke 可直接执行：

```bash
uv run python scripts/agent_server_smoke.py --run-date 2026-09-03 --approve
```

脚本只输出 Thread、业务 Run、interrupt、最终状态和副作用计数，不打印模型输入全文或凭据。

`langgraph dev` 会明确提示它只用于开发和测试。本集用它完成 P0 集成，不把它安装成长期 `launchd` 服务。

## 3. 连接 DeepSeek 或本地模型

### DeepSeek 云端

```dotenv
LOCAL_SECRETARY_PROVIDER=cloud
LOCAL_SECRETARY_CLOUD_BASE_URL=https://api.deepseek.com
LOCAL_SECRETARY_CLOUD_MODEL=<verified-model-id>
LOCAL_SECRETARY_CLOUD_API_KEY=<read-from-secret-store>
```

这条路径会把请求正文发送到 DeepSeek。首次只使用课程里的公开合成资料。测试目标不是“接口返回 200”，而是 Agent Server 创建 Thread/Run、DeepSeek 生成简报、Run 停在审批、批准后完成。

### Ollama + 本地模型

```bash
ollama pull qwen3:8b
```

```dotenv
LOCAL_SECRETARY_PROVIDER=local
LOCAL_SECRETARY_LOCAL_RUNTIME=ollama
LOCAL_SECRETARY_MODEL=qwen3:8b
LOCAL_SECRETARY_MODEL_BASE_URL=http://127.0.0.1:11434/v1
LOCAL_SECRETARY_MODEL_API_KEY=ollama
```

Ollama 是模型服务；`qwen3:8b` 或本地 DeepSeek 模型是被它加载的权重。换成通过本集任务检查的本地 DeepSeek 模型，推理仍留在 Mac。

### 移动硬盘 外接盘

模型权重可以放在 移动硬盘，业务 SQLite 和运行时数据库留在内置盘。盘速影响加载，不会增加统一内存。模型盘断开、memory pressure 持续过高或频繁 swap 时停止当前本地 Run；如要改用 cloud，明确修改 provider 后创建新 Run。

swap 大通常不要求重启：先停模型和失控进程，等待系统回收，再看 `memory_pressure`。只有压力持续异常或系统已失去响应时才重启。

## 4. 对话、审批、调试与观测

| 工具          | 用途                            | 不承担什么                          |
| ------------- | ------------------------------- | ----------------------------------- |
| Agent Chat UI | 日常消息、Thread 继续、结果展示 | 不保存第二份业务运行状态            |
| Agent Inbox   | 集中处理 accept/edit/ignore     | respond 要等反馈重写分支完成        |
| Studio        | P0 调试 graph、state 与 stream  | 不是严格离线 UI，也不是日常生产入口 |
| Phoenix       | 本机 Trace、Eval、数据集与实验  | 不替代 Agent Server 的 Thread/Run   |

Agent Chat UI 和 Inbox 都连接同一个 Agent Server。Inbox 示例代码存在版本漂移风险，所以 accept、edit、ignore 必须逐项联调，并确认 respond 没有显示。Phoenix 可免费自托管，但当前采用 Elastic License 2.0；课程称它为“源码可用、自托管”，不写成 MIT 项目。

Chat UI 按官方仓库执行 `pnpm install && pnpm dev`，首次设置 URL 为 `http://localhost:2024`、Graph ID 为 `local_secretary`。Inbox 当前仓库使用 `yarn install && yarn dev`，在 Settings 中添加相同 URL 与 Graph ID。Node 项目通常使用 pnpm，但这里尊重 Inbox 仓库自己的包管理约定。

## 5. 独立运行 Dify

使用 OrbStack 启动固定版本 Dify `1.16.1`，安装并配置 DeepSeek，导入 `dify/workflow.code-only.dsl.yml`。这份 DSL 不启动 Agent Server，也不调用本机 `local-secretary:8765`。

主链为“准备证据 → DeepSeek 起草 → 校验 → 最多修复一次 → Human Input → 应用 `selected_item_ids`”。使用与 A 路线相同的 `query`、`run_date` 和公开合成资料；Dify 只保存自己的 Workflow Run。完整输入与验收见 [Dify smoke test](../../dify/smoke-test.md)。

## 6. 选择 Cron、Trigger 还是 Webhook

| 方式              | 适合                                        | 操作判断                           |
| ----------------- | ------------------------------------------- | ---------------------------------- |
| 手动              | 首次导入、历史回填、重新建索引、高风险动作  | 需要本人决定开始时间               |
| Agent Server Cron | 每日简报、RSS 轮询、夜间索引、备份、清理    | 时间到了就运行；允许分钟级延迟     |
| Webhook           | GitHub push、表单提交、同步完成、第三方回调 | 外部系统确有事件接口，且需要低延迟 |

Cron 创建时显式设置 `timezone: Asia/Shanghai`，先 `enabled: false`。确认 schedule、input 和下一次执行时间后再启用；调试 Cron 用完即删。

Webhook 先问三个问题：来源签名能否验证、事件 ID 能否作为幂等键、失败后谁负责重试。Agent Server 已提供 Runs API 和完成回调；只有第三方 payload 必须验签与转换时，才在 `http.app` 中增加一条 domain route。不要再建独立 Run 表、调度器和通用审批 API。

## 7. 健康、重启与恢复

检查分三层：

1. `GET /ok`：Server 进程能回应。
2. `POST /assistants/search`：graph 已加载。
3. 创建 Thread/Run 并读取 state：业务链和 checkpoint 可用。

模型还要单独探测：Ollama 看 `/api/tags`；DeepSeek 看一次受控合成请求。不要把模型错误误判成 Agent Server 需要重启。

重启演练：

1. 创建 Run，让它停在 `review_brief`。
2. 记录 `thread_id` 和 checkpoint。
3. `Ctrl-C` 停止 `langgraph dev`，用同一命令启动。
4. 查询原 Thread state，确认 interrupt 仍在。
5. 通过 Inbox 接受审批。
6. 重复相同审批，确认副作用计数仍为 1。

进程重启与任务恢复是两件事。进程管理器只负责重新拉起；Thread/checkpoint、业务幂等键和 outbox 决定任务能否安全继续。

Dify 也要单独演练：Run 停在 Human Input 时停止并恢复 Compose，从运行历史打开同一个 Run 再提交。表单恢复和顶层 Run 状态要分开记录；不要用新 Run 代替原 Run。

## 8. 课程双实现，任务单状态所有者

### A. standalone Agent Server

保留现有 LangGraph 图，使用官方 standalone 形态、Postgres、Redis 和容器 restart policy。先确认相应生产许可。`langgraph up` 用来验证容器化生产形态，不是绕过许可的长期方案。

### B. Dify 自托管

Dify 成为分配给它的任务的 Run/Trigger/UI 唯一状态所有者，调用 Ollama 或 DeepSeek。不要再经过一套自建通用 FastAPI 再进入 LangGraph。Dify Compose 依赖较多，选它要接受更高内存、容器升级和备份成本。

课程在每一集保留 A、B 两条实现，用相同 contract 做比较；真实任务只能分配给其中一边。若某一路线需要大规模改写业务契约，停止该路线并如实记录差距，不用另一条路线的结果代替。

## 停止线

- `langgraph dev` 被当成长期开机服务：停止，进入正式选型。
- Agent Server、Dify 或业务 SQLite 同时保存同一任务的位置：停止，收回到该任务唯一状态所有者。
- 任意输入在所选模型失败后自动跨 provider 重试：停止，保留失败 Run 后显式选择新 provider。
- Webhook 没有来源签名、时间戳或幂等键：拒绝接收。
- Phoenix、日志或 Trace 出现 API Key：先修脱敏，再继续联调。
- 本地模型持续高 memory pressure、频繁 swap 或外接盘掉线：停模型，降模型/上下文/并发。
- 任一 UI 接入迫使重写超过三分之一业务契约：停止该路线并记录差距。

现场命令、画面和验收见 [recording](recording/)。旧 FastAPI 路径仅保留为运行时机制实验，不再是 Episode 00 部署目标。
