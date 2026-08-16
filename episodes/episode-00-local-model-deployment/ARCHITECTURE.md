# 本地 Agent 的组件关系

Dify、LangGraph、Agent Server、Ollama、本地模型和 DeepSeek 不是一组同层替代品。先判断它们各自负责什么，再决定如何组合。

## 六层架构

```mermaid
flowchart TB
    E["入口<br/>Chat UI / Inbox / Dify UI / Webhook"] --> R["Agent 运行时<br/>Agent Server 或 Dify"]
    R --> G["业务编排<br/>LangGraph graph 或 Dify workflow"]
    G --> B["业务数据<br/>来源 / 候选 / 审批 / outbox"]
    G --> P["模型服务<br/>Ollama / MLX / DeepSeek API"]
    P --> M["模型<br/>Qwen / 本地 DeepSeek / 云端 DeepSeek"]
    O["进程与观测<br/>Compose / launchd / Phoenix"] -.管理与观测.-> R
    O -.管理与观测.-> P
```

| 名称          | 所在层                 | 负责                                                 | 不负责                                    |
| ------------- | ---------------------- | ---------------------------------------------------- | ----------------------------------------- |
| LangGraph     | 业务编排库             | State、node、edge、interrupt、durable execution 语义 | 单独一个 Python graph 不是完整服务        |
| Agent Server  | Agent 运行时           | Assistant、Thread、Run、Cron、Store、API、checkpoint | 不替你定义来源、审批和副作用语义          |
| Dify          | 运行时与可视化应用平台 | Workflow/Agent、UI、Trigger、运行记录和管理能力      | 不等于本地模型，也不要求再套 Agent Server |
| Agent Chat UI | 交互入口               | 向 Agent Server 创建/继续 Thread                     | 不应拥有第二份 Run 状态                   |
| Agent Inbox   | 人工审批入口           | 显示并响应中断                                       | 不替代业务审批规则                        |
| Phoenix       | 观测与评测             | Trace、数据集、实验和 Eval                           | 不保存工作流 checkpoint                   |
| Ollama / MLX  | 本地模型服务           | 加载权重、管理内存、开放推理 API                     | 不决定业务流程                            |
| 本地模型      | 权重与推理算法         | 在本机生成结果                                       | 权重文件不会自己监听端口                  |
| DeepSeek      | 模型家族或云端 API     | 本地权重可由 Ollama 加载；云端 API 负责远程推理      | 仅凭名字不能判断数据位置                  |

## A 路线：Agent Server / LangGraph

```text
Agent Chat UI / Agent Inbox / Studio
  → Agent Server
  → 本课程 LangGraph 业务图
  → 业务 SQLite
  → Ollama/MLX 本地模型 或 DeepSeek API
  → Phoenix Trace
```

Agent Server 是 A 路线的通用运行状态所有者。业务 SQLite 只保存 A 路线的领域数据：来源、版本、知识候选、审批决定和 outbox。原来的自建 FastAPI Web UI、通用 Webhook、`/healthz`、`/readyz` 和运行列表不再属于部署主线。

## B 路线：Dify

```text
Dify UI / API / Trigger
  → Dify workflow/agent
  → Dify 自己的运行状态和数据库
  → Ollama 本地模型 或 DeepSeek API
```

Dify 是 B 路线的唯一运行时。课程当前使用 Code + DeepSeek Workflow 在 Dify 内完成证据准备、模型起草、校验、一次修复和 Human Input；业务逻辑也可以是 Dify 工具或很小的 domain service，但不要形成：

```text
Dify → 自建通用 FastAPI → Agent Server → LangGraph
```

这条链把一次任务拆成多个 Run 所有者，审批、重试和恢复都更难解释。课程会同时运行 A、B 的合成样本，但它们是两次独立运行，不共享 Run ID、checkpoint 或审批记录。

## DeepSeek 的两条路径

```text
Agent Server 或 Dify → Ollama → 本地 DeepSeek 权重
```

推理在本机，数据是否离开 Mac 取决于其它工具和观测配置。

```text
Agent Server 或 Dify → https://api.deepseek.com → DeepSeek 云端模型
```

请求离开 Mac，本机没有 DeepSeek 服务可重启。故障时检查网络、凭据、限流和供应商状态。

## 谁保存什么

| 状态                 | Agent Server 路线          | Dify 路线                      |
| -------------------- | -------------------------- | ------------------------------ |
| 对话与 Run           | Thread / Run               | Dify 会话与运行记录            |
| 工作流 checkpoint    | Agent Server 持久层        | Dify 持久层                    |
| 定时配置             | Agent Server Cron          | Dify Trigger/调度              |
| 来源与知识候选       | 业务 SQLite/Postgres       | 业务库或 Dify 明确管理的数据集 |
| 审批决定与外部副作用 | 业务审批表、幂等键、outbox | Dify 流程加明确的业务幂等记录  |
| Trace/Eval           | Phoenix 或所选观测后端     | Dify 日志加所选观测后端        |

课程每一集都在两列分别体现同一个概念。真实任务只能进入一列；可以做相同样本的独立对齐实验，不能让两个运行时同时推进同一个业务 Run。

## 端口与进程

| 组件            | 常见端口          | 停止后的表现                      | 先做什么                        |
| --------------- | ----------------- | --------------------------------- | ------------------------------- |
| `langgraph dev` | `127.0.0.1:2024`  | Chat UI、Inbox、Runs API 不可用   | 看前台日志；P0 手动重启         |
| Agent Chat UI   | `127.0.0.1:3000`  | 对话界面不可用，Server 可继续     | 重启 UI，不重启业务 Run         |
| Phoenix         | `127.0.0.1:6006`  | Trace UI 暂停，Agent 应按策略继续 | 重启 Phoenix，检查采集配置      |
| Ollama          | `127.0.0.1:11434` | 本地模型请求失败                  | 检查 `/api/tags` 后重启模型服务 |
| MLX 服务        | 依项目设置        | 该本地模型请求失败                | 检查盘、内存和日志后重启        |
| Dify            | 多容器、多端口    | Dify UI、API 和流程暂停           | `docker compose ps` 和目标日志  |
| DeepSeek API    | 云端              | 云端模型调用失败                  | 不重启 Mac 进程                 |

端口是常见值，不是协议保证。用当前配置、OpenAPI 和 `lsof` 核对。

## 移动硬盘、内存与 swap

适合放在 移动硬盘：模型权重、可重建模型缓存、大型只读素材。适合留在内置盘：业务 SQLite、Agent Server/Postgres 数据、审批记录、密钥和日志索引。

外接盘快，只能缩短模型加载和换入等待。模型运行是否稳定还取决于统一内存、上下文长度、量化、并发和系统负载。swap 变大是内存压力的结果，不是必须重启的开关；先停模型和高占用进程，确认压力是否恢复。只有异常持续或系统失去响应时再重启。

## 谁负责重启

- P0 的 `langgraph dev`：本人手动，目的是看清错误和恢复证据。
- standalone Agent Server：Docker/Compose/Kubernetes 的 restart policy；依赖 Postgres、Redis 和许可。
- Dify：Dify Compose；先定位目标容器，不默认整套重启。
- 本机 UI 或辅助进程：确需常驻时可由 `launchd` 管理。
- Ollama/MLX：各自的 App、Homebrew service 或受控启动脚本。
- DeepSeek API：无本机进程；做有限重试、退避或等待人工处理。

进程被拉起不等于任务已恢复。恢复必须同时验证原 Thread/checkpoint、业务审批状态和幂等副作用。
