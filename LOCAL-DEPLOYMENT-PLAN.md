# macOS 私有 Agent 本地部署方案

更新日期：2026-08-16

## 结论

课程保留两条同等重要、能够独立运行的实现：

- A：Agent Server 承担 Assistant、Thread、Run、Cron、Store 和 checkpoint；LangGraph 图保留业务流程，Chat UI、Inbox 与 Phoenix 分别承担交互、审批和观测。
- B：Dify 自托管版承担 Workflow Run、Human Input、Trigger、运行历史和界面；`workflow.code-only.dsl.yml` 在 Dify 内完成证据准备、DeepSeek 起草、校验和审批。

两边共享 `workflow-contract.yaml`、公开合成样本和模型契约，不共享 Run、checkpoint、数据库或审批记录。每一集都演示当集概念在两边如何落地；真正部署某个日常任务时，该任务仍只能选择一个状态所有者。

`langgraph dev` 适合本地开发与集成验证；`langgraph up` 适合用 Docker 做生产形态验证。两者都不应被课程描述成无需许可的长期生产部署。对本人每天依赖的本机 Agent，“只有一个用户”也不降低持久化、恢复和许可要求。

## 一、先划清所有权

| 对象                                | 所有者                           | 本项目保留什么                                 |
| ----------------------------------- | -------------------------------- | ---------------------------------------------- |
| Assistant、Thread、Run、Cron、Store | 两条实现各自的运行时；单个任务只能归一边 | 不重复实现运行列表、调度器和通用 Store         |
| 工作流位置与中断                    | Agent Server 与 Dify 分别保存自己的位置 | 业务图中的 node、edge、interrupt 语义          |
| 来源、版本、去重、候选知识          | 业务 SQLite；长期可迁移 Postgres | schema、迁移、数据质量和备份                   |
| 审批含义与副作用                    | 业务代码                         | approve/edit/reject、幂等键、outbox            |
| 模型选择与数据行为                  | 业务配置                         | 显式 cloud/local/fake、请求去向、失败停止线 |
| Trace、评测与故障证据               | Phoenix 加项目测试               | span 属性、评测集、重启与恢复记录              |

业务数据库可以记录 `run_id`、批准结果和 outbox，但不再复制 Thread 当前节点。否则两份状态在重启和重试后迟早不一致。

## 二、目标拓扑

```mermaid
flowchart LR
    C["共同契约 / 合成样本 / 模型参数"] --> G["A：Agent Server + LangGraph"]
    C --> D["B：Dify Workflow"]
    U["Chat UI / Inbox / Studio"] --> G
    W["Dify Web App / Human Input"] --> D
    G --> B["A 独立状态<br/>Thread / Run / SQLite / outbox"]
    D --> DB["B 独立状态<br/>Workflow Run / Postgres / Redis"]
    G --> M["deepseek-v4-flash<br/>或显式本地 Provider"]
    D --> M
    G -. OTLP .-> P["Phoenix<br/>Trace / Eval"]
```

Studio 是开发工具，不是严格离线界面；使用 DeepSeek API 时，请求正文会离开 Mac。只有自托管 UI、运行时、观测和本地 Provider 全部留在本机，才可以称为全本地路径。

数据类型不再自动决定 provider。每个 Run 在启动前显式选择 `cloud`、`local` 或 `fake`：选择 cloud 即表示本次模型请求内容会发给所配置的云服务；选择 local 只保证模型推理留在本机，联网工具仍可能外发请求；fake 只做离线回归。所选 provider 失败时当前 Run 停止，不跨 provider 静默降级。

## 三、P0：两条运行时分别完成集成验证

### 1. 启动 Agent Server

```bash
uv sync --frozen --extra agent-server --extra dev
uv run langgraph dev --no-browser --host 127.0.0.1 --port 2024
```

当前业务图已把同步 SQLite 和模型调用放入工作线程，启动命令不需要 `--allow-blocking`。如果新节点再次触发 blocking I/O 警告，先修节点，不把该参数写进长期启动配置。

### 2. 验证服务和图

```bash
curl -fsS http://127.0.0.1:2024/ok
curl -fsS http://127.0.0.1:2024/assistants/search \
  -H 'content-type: application/json' \
  -d '{"limit": 10}'
```

`/ok` 只证明 Agent Server 回应。Assistant 搜索证明图已加载；再创建一次 Thread/Run、停在审批中断，才证明业务路径可用。不要另写 `/healthz` 和 `/readyz` 来复制这组能力。模型端点仍要单独探测。

### 3. 接入 UI、审批与观测

Agent Chat UI：

```bash
git clone https://github.com/langchain-ai/agent-chat-ui.git
cd agent-chat-ui
pnpm install
pnpm dev
```

首次打开 `http://localhost:3000`，填写 Deployment URL `http://localhost:2024`，Assistant/Graph ID `local_secretary`。也可使用 `NEXT_PUBLIC_API_URL`、`NEXT_PUBLIC_ASSISTANT_ID` 和空的 `NEXT_PUBLIC_AUTH_SCHEME` 跳过设置页。

Agent Inbox：

```bash
git clone https://github.com/langchain-ai/agent-inbox.git
cd agent-inbox
yarn install
yarn dev
```

在 Settings 中增加 Inbox：Graph ID `local_secretary`，Deployment URL `http://localhost:2024`。当前界面对 API Key 的要求必须现场确认；不要为了绕过设置把真实 Key 写进客户端代码。审批中断使用 `action_request`、`config`、`description` 结构。

Phoenix：

```bash
export PHOENIX_TELEMETRY_ENABLED=false
export PHOENIX_WORKING_DIR="$PWD/runtime/phoenix"
uv run --extra observability phoenix serve
```

在 Agent 的 `.env` 中设置 `LOCAL_SECRETARY_OTLP_ENDPOINT=http://127.0.0.1:6006/v1/traces`，并用 `--extra observability` 安装 OpenInference 的 LangChain instrumentation。Phoenix 默认监听 `6006`；明确工作目录。Studio 只用于 P0 调试；严格离线录制不打开 Studio。

Agent Inbox 主仓库仍活跃，但其 Python 示例仓库已经归档。因此 P0 必须真实验证本业务启用的 accept、edit、ignore，并确认 respond 被隐藏；不能只看 README 判断兼容。等业务图有正式的“反馈后重写”分支，再开放 respond。

### 4. 验证 DeepSeek

`.env` 中使用项目已有的 DeepSeek 配置：

```dotenv
LOCAL_SECRETARY_PROVIDER=cloud
LOCAL_SECRETARY_CLOUD_BASE_URL=https://api.deepseek.com
LOCAL_SECRETARY_CLOUD_MODEL=<verified-model-id>
LOCAL_SECRETARY_CLOUD_API_KEY=<read-from-secret-store>
```

只用公开合成资料做首次 Run。通过条件是：Agent Server 创建 Thread/Run，DeepSeek 返回结构化简报，Run 停在 `review_brief`，Inbox 批准后继续到 `completed`。不要在终端、幻灯片或录屏中显示 `.env` 内容。

### 5. 验证 Cron

每日简报、RSS 轮询、夜间索引、备份和清理适合 Cron。创建时总是显式写 IANA 时区，例如 `Asia/Shanghai`；先以 `enabled=false` 创建，查询确认后再启用。删除不用的 Cron，避免历史调试任务继续运行。

Webhook 只用于 GitHub push、表单提交、文件同步完成等真实事件。优先使用 Agent Server 的 run webhook/现有 API；只有需要验证第三方签名、转换专有 payload 时，才通过 `http.app` 加一条很薄的 domain route。该 route 不保存第二份 Run 状态。

### 6. 做一次重启恢复

1. 创建 Thread，让 Run 停在审批中断。
2. 记录 `thread_id`、Agent Server `run_id` 和业务 `run_id`。
3. 正常停止并重新启动 Agent Server。
4. 查询原 Thread state，确认 checkpoint 和 interrupt 仍在。
5. 用 Inbox 接受审批，确认同一业务 Run 完成。
6. 重复相同审批，确认 outbox 的 `effect_count` 仍为 1。

`langgraph dev` 的本地持久化只用于 P0。长期方案必须在所选运行时上重新做同一演练。

### 7. 独立验证 Dify

使用 OrbStack 启动 Dify `1.16.1`，配置 DeepSeek `deepseek-v4-flash`，导入 `dify/workflow.code-only.dsl.yml`。这条路线不启动 Agent Server，也不调用 `local-secretary:8765`。

用与 A 路线相同的 `query`、`run_date` 和公开合成资料运行，依次检查：模型参数、`evidence_id` 白名单、最多一次语义修复、Human Input、`selected_item_ids`、关闭页面后的恢复，以及未知条目 ID 的失败关闭。具体步骤见 `dify/smoke-test.md`。

Dify 产生 `idempotency_key` 只是契约输出；没有持久化去重记录时，不把它等同于 LangGraph 路线的 approvals 表和 outbox 效果去重。

## 四、两种实现与任务级选择

| 判断项     | A：standalone Agent Server                        | B：Dify 自托管                               |
| ---------- | ------------------------------------------------- | -------------------------------------------- |
| 适合       | 已有 LangGraph 业务图，希望保留代码控制与标准 SDK | 更重视可视化编排、内置管理界面和社区部署路径 |
| 状态所有者 | Agent Server                                      | Dify                                         |
| 持久依赖   | Postgres、Redis、容器运行时                       | Dify Compose 的完整依赖集合                  |
| 审批入口   | Agent Inbox 或自定义很薄的业务 UI                 | Dify Web App / Human Input；两人分离需投递渠道或自定义前端 |
| 定时       | Agent Server Cron                                 | Dify Trigger/调度能力                        |
| Webhook    | Runs API 或少量 custom route                      | Dify Trigger/API                             |
| 主要约束   | 生产使用许可和 LangSmith 部署边界                 | 容器数量、资源占用、升级与 Dify 许可边界     |

课程和代码库同时保留 A、B 两种实现，但单个业务任务不能双写。禁止的组合是 `Dify → 自建通用 FastAPI → Agent Server`，也禁止同一个 Webhook 同时触发两个运行时并写同一结果。如果任务选 Dify，就让 Dify 拥有该任务状态；如果任务选 Agent Server，Dify 只运行自己的对照样本或其它任务。

## 五、进程管理与重启

### P0

手动启动，保留前台日志。不要为 `langgraph dev` 安装生产型 `launchd` 服务。

### 方案 A

使用官方 standalone 部署形态和容器 restart policy 管 Agent Server、Postgres、Redis。`launchd` 可以负责 Docker/OrbStack 本身或少量本机 UI，但不替代容器编排。重启顺序是数据库与 Redis 健康、Agent Server、Chat UI/Inbox、Phoenix，最后才恢复 Cron。

### 方案 B

按 Dify Compose 管理容器。先看 `docker compose ps` 和目标容器日志，再选择单容器重启或整套重启。`init_permissions` 是一次性任务，退出码为 0 时显示 `Exited` 属于正常状态。画布一直显示“同步数据中”时先检查 `api_websocket`、Nginx 的 `/socket.io/` 路由和 `NEXT_PUBLIC_SOCKET_URL`。升级前备份数据库、对象存储和配置，并保留回退版本。

模型层独立处理：

- Ollama：检查 `/api/tags`，按安装方式重开 App 或 Homebrew service。
- MLX：确认外接模型盘已挂载，再启动模型服务。
- DeepSeek API：本机没有对应进程可重启；检查网络、凭据、限流和供应商状态。

## 六、移动硬盘 与 swap

模型权重可以放在 移动硬盘；业务 SQLite、Agent Server/Postgres 数据和审批记录留在内置盘。外接盘速度主要影响首次加载和模型换入，不解决统一内存不足。

swap 很大通常不必重启 Mac。先停止占内存最多的模型服务和失控进程，等待 macOS 回收内存，再用 Activity Monitor 或 `vm_stat`、`memory_pressure` 检查压力。只有内存压力持续红色、相关进程无法释放、系统明显失去响应，或驱动/模型运行时仍持有异常资源时才重启。重启会清空 swap，但它不是容量规划手段。

本地模型的停止线：持续 memory pressure、频繁 swap-in/out、首 token 延迟失去实用性，或外接盘断连。到达停止线后换小模型、降上下文、减少并发；若要改用 DeepSeek 云端，应保留失败 Run、明确选择 cloud，再创建新 Run。

## 七、验收门槛

一条运行时只有满足自己的条件，才进入该路线的长期验证：

- Chat UI 能创建并继续 Thread。
- Inbox 的 accept/edit/ignore 与业务 approve/edit/reject 可映射；respond 在没有反馈重写分支时保持关闭。
- DeepSeek 与至少一个本地 Provider 都能由相同业务图调用。
- Phoenix 能看到模型、节点、错误和延迟，且未采集密钥。
- Cron 显式时区，禁用创建、启用、删除均可验证。
- 进程重启后原 Thread 可恢复，重复审批没有第二次副作用。
- 集成改动没有触及超过三分之一的业务图。
- Dify 另需通过 Code + DeepSeek 导入、Human Input、`selected_item_ids`、恢复与导出重导入。
- 两条路线使用同一模型契约，但 Run ID、暂停状态和审批记录互不读取。

如果 Agent Server 集成迫使重写超过三分之一的图，或审批界面仍需要大规模自建，停止该路线的 P0 并记录差距；Dify 路线仍按自己的验收表继续。某个日常任务确定状态所有者后，再在该运行时上做 24 小时、72 小时和 7 天分层记录；短测不能写成长期稳定性结论。

## 八、当前实测状态

| 项目                                              | 结果             |
| ------------------------------------------------- | ---------------- |
| Agent Server 0.12.4 启动，无 blocking 参数        | 已通过           |
| `/ok` 与 Assistant 搜索                           | 已通过           |
| Thread/Run 与 `review_brief` 中断                 | 已通过           |
| Agent Inbox accept 结构到业务 approve             | 已通过           |
| DeepSeek API 真实合成任务                         | 已通过           |
| 显式 `Asia/Shanghai` 的禁用 Cron创建、查询、删除  | 已通过           |
| Agent Server 重启后查询原 Thread/checkpoint       | 已通过           |
| Chat UI 浏览器联调                                | 待执行           |
| Agent Inbox 三种启用响应与 respond 隐藏的 UI 联调 | 待执行           |
| Phoenix Trace UI 联调                             | 待执行           |
| standalone Agent Server + Postgres + Redis        | 待许可与部署选择 |
| Dify 1.16.1 + OrbStack Compose                    | 本机部署通过；长期运行未验证 |
| Dify Code + DeepSeek 版                           | 对齐修改完成；导入、运行、恢复与重导入待用户执行 |
| Dify 两级审批对照                                 | 已导出 `workflow.double-check.dsl.yml`；不进入本集验收 |
| Dify 局域网入口                                   | `*:8080` 和本机双地址通过；第二台设备待执行 |
| Dify 长期运行证据                                 | 尚未完成；不能由短测替代 24/72 小时与 7 天记录 |

官方资料入口见 [REFERENCES.md](trainer/REFERENCES.md)，实际测试命令与边界见 [TEST-REPORT.md](trainer/TEST-REPORT.md)。
