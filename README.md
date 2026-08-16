# macOS 私有 Agent：从本地模型到单机稳定运行

这套课程用同一份业务契约实现两条可独立运行的 macOS 私有 Agent：Agent Server / LangGraph 和 Dify。每一集都在两条运行时上体现当集概念，再用同一批公开合成样本比较正常路径、失败路径和恢复证据；不维护平行的自建通用 FastAPI 运行时。

课程按 v0.4 双运行时大纲重制。Episode 01—04 尚未按新业务主线实现；旧材料保存在 `episodes-archived/`，不作为当前成品。

## 当前进度

| 集数       | 主题                                | 状态                             | 本集产出                                                |
| ---------- | ----------------------------------- | -------------------------------- | ------------------------------------------------------- |
| Episode 00 | 把私有 Agent 跑稳，而不是再造运行时 | 双运行时对齐修改完成；实测待执行 | 两条独立运行时、DeepSeek、审批、重启恢复与运行边界      |
| Episode 01 | 从工具调用到有边界的 Agent          | 待重制                           | 两条运行时的工具 schema、模型节点、短工具循环与停止条件 |
| Episode 02 | 阅读来源、工作记忆与三张个人知识表  | 待重制                           | 来源、版本、候选差异、检索与知识表                      |
| Episode 03 | 从个人知识到视频内容的日常工作流    | 待重制                           | 知识审批、简报、选题、提纲和脚本草稿                    |
| Episode 04 | 单机持续运行、恢复、观测与发布回退  | 待重制                           | 备份恢复、Trace、Eval、更新和回退                       |

## Episode 00 快速开始

### A. Agent Server / LangGraph

环境要求：Apple Silicon Mac、Python 3.12、`uv`。

```bash
cd public/course/macos-local-agent-deployment-course
uv sync --frozen --all-extras
uv run pytest
uv run langgraph dev --no-browser --host 127.0.0.1 --port 2024
```

另开终端：

```bash
curl -fsS http://127.0.0.1:2024/ok
curl -fsS http://127.0.0.1:2024/assistants/search \
  -H 'content-type: application/json' \
  -d '{"limit": 10}'
```

`langgraph dev` 是 P0 开发与集成环境，不是长期生产部署。

### B. Dify

用 OrbStack 启动固定版本 Dify，安装并配置 DeepSeek，然后导入 `dify/workflow.code-only.dsl.yml`。完整命令、输入和验收步骤见 [OrbStack 与 Dify 环境](dify/setup-orbstack.md) 与 [Dify smoke test](dify/smoke-test.md)。

两条路线的完整操作见 [Episode 00 讲义](episodes/episode-00-local-model-deployment/README.md) 和 [本地部署方案](LOCAL-DEPLOYMENT-PLAN.md)。

## 两条独立运行时

```text
共同：公开合成输入 + Brief/Approval 契约 + DeepSeek 模型参数 + 验收样本

A. Chat UI / Inbox → Agent Server → LangGraph → 业务 SQLite → Phoenix
B. Dify Web App    → Dify Workflow → Dify PostgreSQL / Redis / Run History

两条路线各自调用 deepseek-v4-flash，各自保存 Run、暂停位置和审批记录。
```

Agent Server 拥有 A 路线的 Assistant、Thread、Run、Cron、Store 和 checkpoint；Dify 拥有 B 路线的 Workflow Run、Human Input 与运行历史。业务 SQLite 只属于 A 路线。旧 `src/local_secretary/web/` 与 `infra/launchd/` 保留为运行机制实验，不再是 Episode 00 部署目标。

课程会持续维护和讲解两条实现。真正部署日常任务时，仍要为每个任务指定唯一状态所有者：

- 获得相应许可后，使用 standalone Agent Server、Postgres 和 Redis。
- 使用 Dify 自托管版，让 Dify 成为该任务的唯一运行时。

禁止 `Dify → 自建通用 FastAPI → Agent Server`，也禁止两边同时消费同一个事件并写同一份业务结果。如果要接第三方 Webhook，只增加验签、payload 转换和幂等所需的很薄 domain route。

## 模型与数据位置

| 运行时               | 模型服务     | 模型                      | 数据边界                             |
| -------------------- | ------------ | ------------------------- | ------------------------------------ |
| Agent Server 或 Dify | Ollama / MLX | 本地 Qwen 或本地 DeepSeek | 推理留在 Mac；仍需检查其它工具与观测 |
| Agent Server 或 Dify | DeepSeek API | 云端 DeepSeek             | 请求正文离开 Mac                     |

模型权重可以放在 移动硬盘；业务 SQLite、运行时数据库、审批记录和密钥留在内置盘。外接盘速度影响加载，不会增加统一内存。swap 很大时先停止模型和高占用进程，再看 memory pressure；通常不必为了清 swap 立即重启。

## 运行资产

```text
langgraph.json
src/local_secretary/agent_server.py
dify/workflow.code-only.dsl.yml
dify/workflow-contract.yaml
episodes/episode-00-local-model-deployment/
├── README.md
├── ARCHITECTURE.md
├── ppt/
│   └── episode-00-macOS私有Agent稳定运行-学员版.pptx
└── recording/
    ├── run-of-show.md
    ├── key-script.md
    ├── screen-plan.md
    ├── live-validation.md
    ├── reading-map.md
    ├── opening-diagram.mmd / .svg / .png
    ├── flow-diagram.mmd / .svg / .png
    └── slides-contact-sheet.png
```

## 数据和权限边界

- 未公开会议、个人笔记、书籍划线和本人点评只走 Local；Local 不可用时停止。
- 公开资料可以显式选择 DeepSeek；不做静默云端降级。
- `.env`、运行时数据库、Thread 持久化文件、token 和真实日志不进入课程包。
- Studio 不是严格离线 UI；严格离线场景使用自托管界面并关闭外部遥测。
- Phoenix 可免费自托管，当前为 Elastic License 2.0；使用时设置 `PHOENIX_TELEMETRY_ENABLED=false`。
- Agent Inbox 的响应格式要真实联调，不依赖已归档示例判断兼容性。

## 证据分层

| 层级            | 能说明什么                                                        |
| --------------- | ----------------------------------------------------------------- |
| Offline         | 代码、依赖、图和业务测试可重复运行                                |
| Agent Server P0 | Server、Assistant、Thread、Run、Cron、interrupt 与重启查询通过    |
| Dify runtime    | Workflow Run、DeepSeek 节点、Human Input、恢复与 Run History 通过 |
| Provider        | 指定 Ollama/MLX 或 DeepSeek 对公开合成输入可用                    |
| UI integration  | Chat UI、Inbox 与 Phoenix 的真实界面联调通过                      |
| Production-like | `langgraph up` + Postgres/Redis 或完整 Dify Compose 验证通过      |
| Long-running    | 24 小时、72 小时、7 天分别记录；短测不能代替长期证据              |

模型性能和 Provider Eval 见 [LOCAL-MODEL-GUIDE.md](LOCAL-MODEL-GUIDE.md)；Episode 00 只要求两条运行时对同一模型契约完成调用与失败检查。
