# macOS 私有 Agent：课程计划

版本：v0.5（2026-08-17）

这套课程的目标不是做一次演示，而是在一台 Mac 上建立一个本人会长期使用的 Local Secretary。课程只讲完成操作所必需的概念；运行时内核、队列、分布式一致性和生产发布体系留给“Agent 生产工程师”系列。

## 课程契约

完成 Episode 00—04 后，学习者应能：

1. 分别部署并操作 Agent Server / LangGraph 与 Dify，两条运行时不互相代理，也不共同推进同一业务 Run。
2. 根据任务的不确定性选择 one-shot、workflow、routing、parallelization、ReAct、Plan-and-Execute、Evaluator–Optimizer 或 Orchestrator–Workers，而不是把所有 LLM 流程都叫 Agent。
3. 为每次 Run 显式选择 `cloud`、`local` 或 `fake`；知道 cloud 会把本次模型请求内容发出 Mac，但不按数据类型硬编码禁止云模型。
4. 让计划在执行中接受证据检查；来源冲突、不可用或计划无效时，保留已完成工作并修订未执行步骤。
5. 让日报、知识更新和内容工作流具备来源、状态、停止条件、人工检查、重启恢复、Trace 和可重复 Eval。

## 两条运行时，一个业务契约

```mermaid
flowchart LR
    I["同一输入 Bundle 与输出 Contract"] --> A["Agent Server / LangGraph"]
    I --> B["Dify Workflow"]
    A --> AS["A 自己的 Thread / Run / checkpoint"]
    B --> BS["B 自己的 Workflow Run / history"]
    AS --> O["同一组离线验收断言"]
    BS --> O
```

课程每一集都给出两条独立实现。真实日常任务只能指定其中一个状态所有者；另一条运行时用于学习、迁移或对照，不同时写同一结果。

## 模型与数据策略

`cloud`、`local`、`fake` 是每次运行的显式配置，不是失败后的降级顺序：

| 模式 | 用途 | 数据行为 | 失败行为 |
| --- | --- | --- | --- |
| `cloud` | 当前主线使用 DeepSeek API | 本次模型请求内容离开 Mac | 记录失败并停止，不自动切 local |
| `local` | Ollama / MLX 上的本地模型 | 模型推理留在 Mac；联网工具仍可能外发 | 记录失败并停止，不自动切 cloud |
| `fake` | 离线回归、课程跟做、故障注入 | 不调用真实模型 | 只证明控制流和契约，不证明模型质量 |

私人笔记、会议资料和公开信号都可以由操作者显式选择 cloud 或 local。课程必须在运行前显示所选模式，并在结果中记录实际 provider 与 model。任何跨 provider 切换都要创建新的 Run 或由本人明确重新执行。

## 贯穿产品

Local Secretary 由三个相互独立的日常任务组成，而不是一个无限职责的总 Agent：

| 任务 | 输入 | 推荐控制模式 | 输出 | 首次出现 |
| --- | --- | --- | --- | --- |
| `supply_research` | Product Hunt、GitHub Trending、Hugging Face 的昨日 HKB 日报 | 固定外层 workflow + 可修订 Plan-and-Execute | 带证据的产品供应侧早报 | Episode 01 |
| `reading_knowledge_update` | Readest 的显式 delta；首次运行可接受 full backfill | workflow + routing + Evaluator–Optimizer | 概念、关系、流程表候选差异 | Episode 02 |
| `morning_brief_compose` | 前两个任务的已完成结果 | 确定性 workflow | 一份晨间阅读入口 | Episode 03 |

三项任务可以同属一个 Local Secretary 产品，但在 LangGraph 中使用不同 Graph ID，在 Dify 中使用不同 App。任一子任务失败，不得伪造另一子任务的成功；合成器应显示缺失部分。

## Episode 计划

| 集数 | 主题 | 真实操作 | 两条运行时的可检查产出 | 状态 |
| --- | --- | --- | --- | --- |
| 00 | 把 Agent 跑稳，而不是再造运行时 | 启动、审批、Cron、重启恢复、Phoenix | 两份独立 Run 与恢复证据 | 已实现；长期实测继续积累 |
| 01 | 为产品研究选择 Agent 模式 | 打包三源信号、全量扫描、规划、逐步核验、冲突后重规划 | `SupplyResearchReport`、`plan_history`、provider 记录 | 已实现 |
| 02 | 增量读书笔记与三张知识表 | 合并 highlight/comment、读取 delta、生成候选差异、人工接受 | 概念表、关系表、流程表的候选 patch | 待实现 |
| 03 | 把两个任务合成每天会看的早报 | 等待上游状态、合成产品信号与昨日笔记复习、生成内容候选 | 有缺失标记的晨报和内容草稿 | 待实现 |
| 04 | 单机持续运行、观测、恢复与更新 | 定时、幂等、超时、重启、备份、Trace、Eval、回退 | 24h/72h/7d 运行记录与恢复演练 | 待实现 |

## Episode 01 执行计划（约 60 分钟）

| 时间 | 讲什么 | 现场动作 | 得到什么 |
| --- | --- | --- | --- |
| 00:00–06:00 | 昨日三源信号与 one-shot 基线 | 查看完整输入，识别“一次总结”无法暴露的研究步骤 | 真实任务与失败对照 |
| 06:00–16:00 | 常见单 Agent workflow 与多 Agent orchestration 名称 | 把常见模式放到“确定性、动态性、并发和控制权”四个轴 | 模式词典 |
| 16:00–23:00 | 选择模式的决策树 | 对供应研究、读书笔记、晨报合成分别做选择 | 三项任务的模式结论 |
| 23:00–31:00 | 输入、证据、Plan 与报告契约 | 打包三源 Markdown，检查全量 ID 和 input version | `SupplySignalBundle` |
| 31:00–42:00 | LangGraph Plan-and-Execute | 运行 Planner → Executor → Evaluator，查看条件边 | LangGraph 报告与 plan history |
| 42:00–53:00 | Dify Plan-and-Execute | 导入 DSL，检查 Loop、HTTP、Evaluator 和变量更新 | Dify 报告与 plan history |
| 53:00–58:00 | 计划不是一次性文本 | 注入来源不可用或冲突，保留已完成步骤并重规划 | plan_version 增加的证据 |
| 58:00–60:00 | 停止条件与 provider 边界 | 检查步数、修订次数和显式 provider | 可执行停止清单 |

## Episode 02 边界

读书笔记不和供应侧研究共用一张图。原因不是数据是否私有，而是状态、幂等和写入语义不同：供应研究是只读调查；读书笔记需要识别新增、修改、删除，并形成三张知识表的候选 patch。首次 `highlights-full-*.json` 是 backfill，之后应消费导出器生成的 delta，不通过日期字段猜增量。

最终晨报可以同时展示“昨日产品信号”和“昨日读书笔记复习”，但它是第三个确定性合成任务，不负责重跑或修复两个上游任务。

## 模式命名依据

课程采用业界文档中反复出现、能映射到操作的名称。Anthropic 区分 workflow 与 agent，并列出 prompt chaining、routing、parallelization、orchestrator-workers、evaluator-optimizer；LangGraph 使用相同的一组 workflow 模式；OpenAI Agents SDK 区分 manager/agents-as-tools 与 handoff；Microsoft 的当前架构文档还列出 sequential、concurrent、group chat、handoff 与 Magentic/adaptive planning。Dify 把 Agent Strategy 定义为决定“调用哪些工具、按什么顺序、何时停止”的推理循环。详细决策树与边界见 Episode 01。

- [Anthropic：Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
- [LangGraph：Workflows and agents](https://docs.langchain.com/oss/python/langgraph/workflows-agents)
- [OpenAI Agents SDK：Agent orchestration](https://openai.github.io/openai-agents-python/multi_agent/)
- [Microsoft：AI Agent Orchestration Patterns](https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/ai-agent-design-patterns)
- [Dify：Choose a Plugin Type](https://docs.dify.ai/en/develop-plugin/getting-started/choose-plugin-type)
