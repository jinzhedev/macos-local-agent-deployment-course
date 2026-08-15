# macOS 私有 Agent：从本地模型到单机稳定运行

这套课程用同一套业务代码完成供本人日常使用的 macOS 私有 Agent。当前先完成 Episode 00：复用 Agent Server 或 Dify 这样的成熟运行时，把对话、审批、定时、观测和重启恢复跑通；不再维护一套平行的 FastAPI 运行时。

课程按 [v0.3 更新版大纲](REVISED-COURSE-OUTLINE-2026-08-15.md) 重制。Episode 01—04 尚未按新业务主线实现；旧材料保存在 `episodes-archived/`，不作为当前成品。

## 当前进度

| 集数       | 主题                                | 状态                              | 本集产出                                                    |
| ---------- | ----------------------------------- | --------------------------------- | ----------------------------------------------------------- |
| Episode 00 | 把私有 Agent 跑稳，而不是再造运行时 | 已重制；UI 与长期运行时选型待完成 | 架构边界、Agent Server P0、Cron、审批、重启恢复、长期二选一 |
| Episode 01 | 从工具调用到有边界的 Agent          | 待重制                            | 工具 schema、短工具循环、StateGraph、Dify 对照              |
| Episode 02 | 阅读来源、工作记忆与三张个人知识表  | 待重制                            | 来源、版本、候选差异、检索与知识表                          |
| Episode 03 | 从个人知识到视频内容的日常工作流    | 待重制                            | 知识审批、简报、选题、提纲和脚本草稿                        |
| Episode 04 | 单机持续运行、恢复、观测与发布回退  | 待重制                            | 备份恢复、Trace、Eval、更新和回退                           |

## Episode 00 快速开始

环境要求：Apple Silicon Mac、Python 3.12、`uv`。

```bash
cd public/course/macos-local-agent-deployment-course
uv sync --frozen --extra agent-server --extra dev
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

`langgraph dev` 是 P0 开发与集成环境，不是长期生产部署。详细操作见 [Episode 00 讲义](episodes/episode-00-local-model-deployment/README.md)，完整选型与部署路径见 [本地部署方案](LOCAL-DEPLOYMENT-PLAN.md)。

## 当前主线架构

```text
Agent Chat UI / Agent Inbox / Studio
  → Agent Server
  → 本课程 LangGraph 业务图
  → 业务 SQLite + Ollama/MLX 或 DeepSeek API
  → Phoenix Trace
```

Agent Server 拥有 Assistant、Thread、Run、Cron、Store 和 checkpoint；业务 SQLite 只保存来源、候选、审批决定和 outbox。旧 `src/local_secretary/web/` 与 `infra/launchd/` 保留为运行时机制实验，不再是 Episode 00 部署目标。

长期运行必须二选一：

- 获得相应许可后，使用 standalone Agent Server、Postgres 和 Redis。
- 使用 Dify 自托管版，且让 Dify 成为唯一运行时。

禁止 `Dify → 自建通用 FastAPI → Agent Server`。如果要接第三方 Webhook，只增加验签、payload 转换和幂等所需的很薄 domain route。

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

| 层级            | 能说明什么                                                     |
| --------------- | -------------------------------------------------------------- |
| Offline         | 代码、依赖、图和业务测试可重复运行                             |
| Agent Server P0 | Server、Assistant、Thread、Run、Cron、interrupt 与重启查询通过 |
| Provider        | 指定 Ollama/MLX 或 DeepSeek 对公开合成输入可用                 |
| UI integration  | Chat UI、Inbox 与 Phoenix 的真实界面联调通过                   |
| Production-like | `langgraph up` + Postgres/Redis 或完整 Dify Compose 验证通过   |
| Long-running    | 24 小时、72 小时、7 天分别记录；短测不能代替长期证据           |

最新结果见 [TEST-REPORT.md](TEST-REPORT.md)。模型性能和 Provider Eval 见 [LOCAL-MODEL-GUIDE.md](LOCAL-MODEL-GUIDE.md)，不作为 Episode 00 主线。
