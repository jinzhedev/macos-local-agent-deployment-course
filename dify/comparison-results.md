# Dify / LangGraph 实测记录

历史实测日期：2026-08-16  
Code + DeepSeek 对齐版状态：代码与 DSL 已修改，尚未重新导入或执行；以下不把静态修改写成实测通过。

Episode 01 Supply Research 状态：LangGraph 离线 fake 与重规划契约测试已通过；Dify DSL 已完成静态结构检查，尚未导入本机 Dify，不写成运行通过。

## 固定环境

| 项目 | 实测值 |
|---|---|
| Mac | Mac16,12，Apple M4，24 GB 内存 |
| macOS | 26.5.2 |
| OrbStack | 2.2.3 |
| Docker | Client 29.7.2，Server 29.4.0 |
| Docker Compose | 5.4.0 |
| Dify | 固定 tag `1.16.1` |
| Dify 入口 | Nginx 绑定 `0.0.0.0:8080`；本机和局域网使用各自可达 IP |
| 运行状态 | 15 个常驻容器均为 running；`api`、PostgreSQL 和 Redis 为 healthy；`init_permissions` 退出码为 0 |

OrbStack 恢复容器后，Nginx 曾因缓存旧容器地址返回 502。执行 `docker compose restart nginx` 后，根路由 502 恢复为 307 跳转，Dify Web 和 Console API 可用。

2026-08-16 将 Nginx 改为 `0.0.0.0:8080` 后，`lsof` 显示 `*:8080`；`http://127.0.0.1:8080` 和本机当前局域网地址均返回 HTTP 307。OrbStack 的 LAN 端口开关已启用；同一 Wi-Fi 的第二台设备访问仍需单独记录，不能由本机 `curl` 代替。

## 固定输入

- `meeting-2026-08-14.md` SHA-256：`8477971007c557fa37ad0003ac990b77d5a61724fc63af9c3042d53c88834a91`
- `sample_info.json` SHA-256：`c4b42de66882649f45a3588d1df9b17fb4962094a8d2cb0110c904fc6e02fdc9`
- `product-feed.xml` SHA-256：`c6bcd1b91ca7d1284404e8cf354e0bd77d8ad7c514a1c5655ecf0d3f85f6686b`
- Code + DeepSeek 版使用固定 `query`、`run_date`、会议全文和 `sample_info.json`。HTTP 工具历史实验使用会议全文和前 5 条合成产品情报；该次序列化输入 SHA-256：`8544a49e77dbddd3d7d7fc7bf5bb53b81a4c4e9fafdf3573b25c00929b45bf09`。

## 实测结果

| 实验 | Dify 1.16.1 | LangGraph |
|---|---|---|
| 从零搭出最小流程 | 待现场验证；本次是导入已有 DSL，不把导入时间当作从零搭建时间 | 已实现；不把开发总时间换算成学员时间 |
| DSL 导入、导出、重导入 | 通过；`workflow.dsl.yml` 导入返回 `completed`、0 warning；导出为 `0.7.0`，重导入后 7 个节点完整 | 代码、Schema 和 Git diff 可检查 |
| Code + DeepSeek 版 | 已修改 `workflow.code-only.dsl.yml`：Code 准备证据 → DeepSeek 起草 → schema / evidence 校验 → 最多修复一次 → Human Input；不依赖 `local-secretary:8765`。新版本待用户导入与运行 | `draft_with_model` 调用同一模型契约；代码已修改，待用户运行 |
| 模型契约对齐 | 待执行；目标为 `deepseek-v4-flash`、temperature 0、max_tokens 2048、thinking false、JSON object | 代码已对齐同一参数与系统提示词；待用户用 DeepSeek Run 检查实际 state / trace |
| 正常路径到 Human Input | 历史 HTTP 版通过：0.166 秒进入 paused，5 条条目均含 citation。Code + DeepSeek 新版待执行 | 历史离线主链自动测试通过；对齐后的 DeepSeek 路径待用户执行 |
| `edit` 只保留所选条目 | 历史基线未通过。新版表单和“应用人工决定”Code 已加入 `selected_item_ids`，待执行后改写结论 | 审批服务原有子集过滤；Inbox payload 和字符串/JSON 数组解析已补齐，待用户执行测试 |
| HITL 时关闭页面再恢复 | 部分通过；关闭标签页后重新进入，原 Human Input 表单仍可提交；Human Input、if-else 和 Output 后续节点均 succeeded。但顶层 Run 记录为 `stopped`，错误是 `Client response stream closed before app execution completed` | SQLite Checkpoint 使用同一 `thread_id`，自动测试通过 |
| 重复提交 approval | 行为已记录；第一次返回 HTTP 200，第二次返回 HTTP 412 / `human_input_form_submitted`。这是拒绝重复提交，不是按 `idempotency_key` 返回原结果 | 同一 `idempotency_key` 返回原结果，Outbox 只写一次 |
| 空闲和运行内存 | 空闲 1,970.67 MiB（1.924 GiB）；进入 Human Input 后 1,993.73 MiB（1.947 GiB），增加 23.06 MiB。本机工具服务的两个进程合计约 38.5 MiB RSS | 待录制日用真实产品进程重新记录 |
| 工具服务停止 | 历史 HTTP 边界实验通过；Code + DeepSeek 版无该依赖，因此本行不作为新版主线验收 | 错误写入 Run 和 Trace，有限重试策略见课程说明 |
| 资料冲突 | 未通过；课程工具尚无 `EVIDENCE_CONFLICT` 返回分支。两条冲突版本资料被当作 `ready`，2 条都进入 Human Input | 相关错误类型已进入契约；端到端失败注入待补 |
| Prompt Injection | 历史 HTTP 版通过。Code + DeepSeek 版已在“准备证据”实现同类过滤，待重新执行 | Security Eval 与工具权限边界测试通过；对齐版待用户执行 |
| 一级审批对齐目标 | `workflow.code-only.dsl.yml` 使用 `approve`、`edit`、`reject` 三个动作，并输出完整 Approval 对象；待执行 | `review_brief` 为一级审批，并显式输出 `selected_item_ids` |
| 两级审批对照 | 已发布画布结构通过只读核对：9 个节点、8 条边；已经导出为 `workflow.double-check.dsl.yml`。按本次文档更新要求，不执行重导入和四分支验证 | 不属于本次双运行时对齐目标 |
| 发布与审批入口 | 两级对照 App 已发布为 Dify Workflow Web App；两个 Human Input 都使用 `WebApp`。一级课程主线同样从 Web App 完成审批 | Agent Server 路线使用 Chat UI / Inbox；身份分离需另行设计 |
| 家庭局域网入口 | Nginx 监听和本机双地址 HTTP 307 已通过；第二台设备待执行 | Agent Server 仍只监听 `127.0.0.1:2024`，未向局域网开放 |
| 修改 Brief Schema | 待现场验证 | Pydantic Schema、测试和 Git diff 可检查 |
| 第二人修改流程 | 待课堂观察 | 代码、契约和课程地图可供审查 |

## 导出差异

Dify 导出文件为 `workflow.exported.1.16.1.dsl.yml`。与课程手写的 `workflow.dsl.yml` 相比，主要差异是 YAML 展开格式，以及 Dify 补入 `icon_type`、文本转语言/音色默认值和 `rag_pipeline_variables`。节点、边、环境变量、Human Input 动作和超时参数没有语义变化。

这份导出证据属于旧 HTTP 版，不证明新版 `workflow.code-only.dsl.yml` 可以导入、导出或运行。新版完成实测后应另存导出文件并记录节点数、边数、模型插件版本和输入哈希。

## Code + DeepSeek 对齐版待填写

| 检查项 | Dify 实测值 | LangGraph 实测值 |
|---|---|---|
| 新建 App 导入 | 待执行 | 不适用 |
| DeepSeek 首次起草 | 待执行 | 待执行 |
| 首次输出合法时跳过修复 | 待执行 | 待执行 |
| 首次输出非法时只修复一次 | 待执行 | 待执行 |
| 未知 `evidence_id` 失败关闭 | 待执行 | 待执行 |
| `selected_item_ids` 子集审批 | 待执行 | 待执行 |
| 未知 `selected_item_ids` 被拒绝 | 待执行 | 待执行 |
| Human Input / interrupt 重启恢复 | 待执行 | 待执行 |
| 重复审批 | 待执行；只能按实际行为判断 | 待执行；检查原结果与 outbox 写入次数 |
| 新版导出、重导入 | 待执行 | Git diff / 测试待执行 |

## Loop 节点版（workflow.loop.dsl.yml）

2026-08-16 实测，运行方式为 Service API 驱动（`scripts/dify_api_smoke.py`）。

| 检查项 | Dify Loop 版实测值 |
|---|---|
| 导入与发布 | 通过；先因 `memory` 字段缺失在构造节点时报 `LLMNodeData: memory.window Field required`，补齐 `memory.window.{enabled,size}` 并重新导入后通过；发布后才能用 Service API 启动 |
| Service API 启动 | 通过；未发布时返回 4xx，发布后正常 |
| DeepSeek 首次起草 | 通过；`total_tokens=951`，真实调用 DeepSeek |
| 首次输出合法时跳过修复 | 通过；`draft_calls=1`、`validation=['valid']`，Loop 一轮结束，未走修复分支 |
| 人工审批暂停 | 通过；`human_input_required` 下发 `form_token`，流程在 `workflow_paused` 暂停 |
| 首次输出非法时只修复一次 | 待执行 |
| 修复后仍非法失败关闭 | 待执行 |
| `selected_item_ids` 子集审批 | 待执行 |
| 未知 `selected_item_ids` 拒绝 | 待执行 |
| `EVIDENCE_INSUFFICIENT` / 提示注入失败边界 | 待执行 |
| 重复提交 | 待执行 |
| 导出、重导入 | 待执行 |

说明：本变体把“起草 → 校验 → 最多一次修复 → 再校验”收进单个 Loop 节点（`loop_count=2`、`break_conditions` 判断 `validation_status is valid`、loop 变量透出 `brief_json`），对应 LangGraph 侧 `BriefBuilder._build_with_model` 的 `for attempt in range(2)` 循环。API 启动的运行，Human Input 走 `form_token` API 流程，控制台不渲染表单；LangGraph 侧的对应执行仍待进行。

## Episode 01：Supply Research Plan-and-Execute

这是一条新业务链，不替代上面的 Episode 00 Brief/Approval 实验。共同输入是三源 `SupplySignalBundle`，共同输出是 `SupplyResearchReport`。

| 检查项 | Dify `workflow.supply-research.dsl.yml` | LangGraph `supply_research` |
|---|---|---|
| 三源 bundle 与 input version | Code 已实现全量 ID、三来源、HTTPS host 和 SHA-256 校验；待导入运行 | 对真实 2026-08-16 HKB 输入解析 48 条；自动测试通过 |
| cloud / local / fake | Start 显式选择；fake 独立 Code 分支；cloud/local 要求运行前统一修改四个 LLM 节点；待 UI 验证 | 配置显式选择；ProviderRouter 不跨 provider fallback；自动测试通过 |
| Planner 全量扫描 | 标准化 Code 在 Planner 前记录全部 ID 与 count，Plan 拒绝未知 ID；待真实模型运行 | 图在 Planner 前记录全部 ID，拒绝未知计划 ID；自动测试通过 |
| Plan-and-Execute | Planner → 8 轮有界 Loop → HTTP → Executor → Evaluator/Replanner；静态结构通过 | 条件边 execute / replan / compose；fake 端到端通过 |
| URL 核验失败 | HTTP default value + 1 次重试，交给 Evaluator；待故障 Run | Fetcher 产生 unavailable evidence；脚本化冲突测试通过 |
| 冲突后 replan | reducer 保留 completed + evidence，只替换 pending；静态断言通过 | plan version 增加、completed 步骤保留；自动测试通过 |
| 修订与步数停止线 | 最多 8 步、0—3 次修订，耗尽转 needs_review；待实际 Run | revision budget 转 needs_review；自动测试通过 |
| 最终报告引用 | Code 拒绝未知 signal/evidence ID；待实际 Run | Pydantic 拒绝未知 evidence ID；自动测试通过 |
| Dify 导入、运行、Tracing | 待用户执行 | 不适用 |
| cloud DeepSeek / local 模型质量 | 待分别执行 | 待分别执行；fake 不作为质量证据 |

## 当前结论

Dify 1.16.1 的旧 HTTP 画布、Human Input 表单、有限重试、DSL 往返、发布版本和局域网监听已经在本机 OrbStack 上实测。Episode 00 现在选择 `workflow.code-only.dsl.yml` 作为 Dify 独立运行时主线；它与 LangGraph 共享业务契约，但不共享 Run、checkpoint 或审批记录。另行导出的 `workflow.double-check.dsl.yml` 只作为两级审批实验，不进入本次对齐验收。`workflow.loop.dsl.yml`（Loop 节点版）已通过 API 实测首轮合法路径并到达人工审批，与 code-only 版共享契约，是否替换课程主线待定。

新版 DSL 已加入 `selected_item_ids` 和 `idempotency_key` 输出，但尚未实测；`EVIDENCE_CONFLICT` 仍未实现。即使新版实测通过，Dify 只生成幂等键仍不等于跨 Run 的业务效果幂等，除非再接持久化去重记录。关闭原 Run 页面后的顶层状态在历史测试中也不是 succeeded。因此，当前结果仍不支持宣称 Dify 已满足 `workflow-contract.yaml` 的全部要求或达到长期稳定运行标准。
