# Episode 01：为每天的产品研究选择 Agent 模式

这一集解决一个会每天发生的真实问题：Local Secretary 在早上读取 HKB 中昨天的 Product Hunt、GitHub Trending 和 Hugging Face 信号，先看完全部输入，再决定哪些值得进一步核验，最后给出带证据的关注项。

本集不从“我要做一个 Agent”出发，而是先判断任务中哪一部分固定、哪一部分需要模型决定。结论是：外层使用确定性 workflow，内层使用有预算、可修订的 Plan-and-Execute。两条运行时分别实现这个控制结构；它们共享输入和输出契约，但不共享 Run 状态。

## 本集完成条件

- 能区分 one-shot、workflow、ReAct、Plan-and-Execute、Evaluator–Optimizer、Orchestrator–Workers 与常见多 Agent orchestration。
- 能用决策树解释为什么供应侧研究不是纯 one-shot、纯 ReAct 或多 Agent。
- 能把三个 Markdown 日报打成一个带 `input_version` 的 `SupplySignalBundle`，并证明没有在 Planner 前漏掉条目。
- 能分别运行 LangGraph Graph ID `supply_research` 和 Dify App `Local Secretary / Supply Research`。
- 能在 `cloud`、`local`、`fake` 中显式选择一次运行的 provider；失败后不静默跨 provider 重试。
- 能让来源冲突或不可用触发 replan，看到 `plan_version` 增加、已完成步骤保留。
- 能用步数、修订次数、证据阈值和 `needs_review` 解释循环为何会停止。

## 1. 先把名字叫对

“Agent 模式”不是一个封闭的标准列表。不同厂商会把单 Agent 控制流、LLM workflow 和多 Agent orchestration 放在不同层级。为了让这些名字可以直接对应面试和官方文档，本课使用三层分类。

### 单任务控制模式

| 名称 | 控制权在哪里 | 适合 | 不适合 |
| --- | --- | --- | --- |
| One-shot | 一次模型调用 | 单步分类、改写、结构化抽取 | 需要工具、验证或中途改路 |
| Prompt Chaining / Sequential Workflow | 代码固定下一步 | 步骤和依赖稳定，前一步输出喂给后一步 | 路径必须运行时决定 |
| Routing | 分类器或规则选一条固定分支 | 输入类别清楚、每类处理方式已知 | 任务需要不断发现新分支 |
| Parallelization / Map-Reduce | 代码 fan-out / fan-in | 子任务独立、需要降延迟或覆盖全量 | 子任务强依赖、结果冲突无法合并 |
| ReAct / Tool Loop | 模型每轮在 reasoning 与 action 间选择 | 每步轻、工具少、路径短而动态 | 需要先审核完整计划或管理复杂依赖 |
| Plan-and-Execute / Planner–Executor | Planner 先形成可检查步骤，Executor 逐步执行 | 多步依赖、成本较高、要求进度和重规划 | 单步请求或固定流水线 |
| Evaluator–Optimizer / Critic–Reviser | 生成器和评估器按明确标准迭代 | 有可判定质量标准，修改会稳定提升结果 | 没有验收标准，只是在“再想一遍” |
| Orchestrator–Workers | Orchestrator 动态拆出未知数量的子任务 | 子任务数量或形状运行前未知，并可并行 | 一个模型加少量工具已经足够 |

Anthropic 和 LangGraph 都把 prompt chaining、routing、parallelization、orchestrator-workers、evaluator-optimizer 作为常见 workflow；ReAct 则是模型在工具循环中决定下一步。生产实现可以混合这些模式，不需要为了使用 “Agent” 这个词而把所有控制权交给模型。

### 多 Agent orchestration

| 名称 | 控制关系 | 何时再考虑 |
| --- | --- | --- |
| Manager / Agents as Tools | 中央 Agent 保留最终回答权，把专门 Agent 当工具 | 多个真正不同的专业子任务需要汇总 |
| Handoff / Triage | 当前 Agent 把会话控制权交给专家 | 专家应直接面对用户，归属只能运行时判断 |
| Group Chat / Debate / Council | 多个 Agent 共享对话，由 manager 控制轮次 | 需要多观点、共识或 maker-checker 过程 |
| Magentic / Adaptive Planning / Task Ledger | manager 动态建立并维护任务账本 | 开放问题、计划事先无法确定、多个专家会实际操作外部系统 |

本集不使用多 Agent。Planner、Executor、Evaluator 是同一任务图中的职责节点，不因为 prompt 不同就自动变成三个独立 Agent。

### 横切能力不是另一种 Agent 模式

Human-in-the-loop、memory/RAG、guardrails、durable execution、retry、idempotency、tracing 和 eval 会横跨多种模式。它们决定系统能否长期运行，但不回答“下一步由代码还是模型决定”。

## 2. 该用哪一种

```mermaid
flowchart TD
    A["任务开始"] --> B{"一步模型调用就能完成？"}
    B -->|是| O["One-shot"]
    B -->|否| C{"步骤、顺序和分支都能预先写死？"}
    C -->|是| D{"子任务彼此独立？"}
    D -->|是| P["Parallelization / Map-Reduce"]
    D -->|否| W["Sequential Workflow / Routing"]
    C -->|否| E{"有明确验收标准，主要动作是反复改同一产物？"}
    E -->|是| V["Evaluator–Optimizer"]
    E -->|否| F{"每步轻、工具少、路径短？"}
    F -->|是| R["ReAct / Tool Loop"]
    F -->|否| G{"需要显式计划、依赖、预算和中途重规划？"}
    G -->|是| PE["Plan-and-Execute"]
    G -->|否| H{"需要动态拆出多个独立 worker？"}
    H -->|是| OW["Orchestrator–Workers"]
    H -->|否| X["缩小任务，或重新定义输入与停止条件"]
```

这是复杂度选择树，不是品牌功能表。若代码可以可靠决定顺序，就保留代码控制；只有运行前无法知道的部分才交给模型。

## 3. 为什么本集选 Plan-and-Execute

三份日报的获取位置固定，输入打包、schema 校验、预算和报告验证也固定，所以外层是 workflow。每天出现哪些候选、应先核验什么、一个来源失败后该换哪个证据则不固定，所以内层需要动态计划。

不选纯 one-shot：一次总结会把“是否看完全部条目”“为何选择候选”“来源冲突后做了什么”藏在一次调用里。

不选纯 ReAct：这项任务每天重复，候选页面访问有成本；我们需要在执行前看到最多 8 步的计划，并在 Trace 中单独比较计划版本。

不选多 Agent：当前只有一个研究目标、一套工具和一个最终报告。增加多个自治 Agent 会增加 token、协调和冲突处理，却没有带来新的权限或专业能力。

## 4. Plan 不是一次性文本

一个可运行的 Plan 至少包含：

```json
{
  "plan_version": 2,
  "rationale": "主候选页面不可用，保留已完成核验并增加替代来源",
  "steps": [
    {
      "step_id": "step-1",
      "signal_id": "github-trending-agent-memory",
      "objective": "核验项目定位",
      "status": "completed"
    },
    {
      "step_id": "step-2",
      "signal_id": "producthunt-agent-console",
      "objective": "核验替代候选",
      "status": "pending"
    }
  ]
}
```

Evaluator 每完成一步只允许做四种决定：

- `continue`：计划仍有效，执行下一个 pending 步骤。
- `replan`：发现冲突、来源不可用或当前计划无法回答问题；保留 completed 步骤和 evidence，只替换未执行部分。
- `finish`：证据已经足够，提前结束未执行步骤。
- `needs_review`：修订预算、步数预算或证据条件已到停止线，交给本人判断。

production 中最危险的不是“模型不会计划”，而是计划失效后仍机械执行。`plan_history`、`revision_count` 与明确停止条件让失败可以复盘。

## 5. 共同输入与输出

两条运行时都读取 `SupplySignalBundle`：

- `run_date`：信号对应日期，不是 Agent 实际启动时间。
- `input_version`：全量信号内容的 SHA-256 指纹。
- `source_files`：相对于 HKB 根目录的三个来源文件；不把本机绝对路径发给模型。
- `signals`：每条含稳定 `signal_id`、source、title、summary 和 URL。

最终都输出 `SupplyResearchReport`：provider、model、全量扫描数、当前 plan version、revision count、status、items、evidence 与 plan history。报告条目只能引用已存在的 `signal_id` 和 `evidence_id`。

## 6. 两条独立实现

```mermaid
flowchart LR
    B["SupplySignalBundle"] --> LG["LangGraph: supply_research"]
    B --> DF["Dify: Supply Research"]
    LG --> LP["Planner"] --> LX["HTTP Executor"] --> LE["Evaluator"]
    LE -->|continue| LX
    LE -->|replan| LP
    LE -->|finish / needs_review| LR["SupplyResearchReport"]
    DF --> DP["Planner"] --> DL["Loop: HTTP + Executor + Evaluator/Replanner"]
    DL -->|bounded| DR["SupplyResearchReport"]
```

LangGraph 用条件边显示 `execute/replan/compose`；Dify 用 Loop variables 保存 `state_json` 和 status。两边都最多执行 8 步、最多重规划 0—3 次，URL 只允许 Product Hunt、GitHub 和 Hugging Face 的 HTTPS host，HTTP 失败进入证据状态而不是换 provider。

`fake` 不访问页面、不调用模型，使用 bundle 内容生成可重复结果。`cloud` 与 `local` 才执行 Planner、页面核验、Evaluator 和 Report Writer。

## 7. 课堂流程（约 60 分钟）

| 时间 | 内容 | 操作 | 检查结果 |
| --- | --- | --- | --- |
| 00:00–06:00 | 真实任务与 one-shot 反例 | 查看三份 HKB 日报 | 确认输入规模与研究问题 |
| 06:00–16:00 | 模式词典 | 给八种单任务模式和四种多 Agent 模式定位 | 能用官方名称解释差异 |
| 16:00–23:00 | 决策树 | 对三个 Local Secretary 子任务做选择 | 得到模式选择记录 |
| 23:00–31:00 | Bundle / Plan / Evidence / Report | 运行 bundle builder | 得到稳定 input version |
| 31:00–42:00 | LangGraph | 运行 fake，再选 cloud 或 local | 得到 report 与 plan history |
| 42:00–53:00 | Dify | 导入 DSL，检查模型节点和 Loop variables | 得到独立 Dify Run |
| 53:00–58:00 | replan | 注入 URL 不可用或 conflict | plan version 增加，completed 不丢失 |
| 58:00–60:00 | 停止与复盘 | 查看 status、revision count、Trace | 说清成功、待人工和失败 |

## 8. 本集停止线

- 标准化节点记录的 `scanned_signal_count` 不等于 bundle 全量条目数：失败，不生成报告。
- Plan 或 Report 引用了未知 `signal_id` / `evidence_id`：失败关闭。
- 来源不可用或冲突，却仍以 high confidence 写入报告：失败。
- 达到 8 步或修订预算后仍在 running：转 `needs_review`。
- 所选 provider 失败：当前 Run 失败；不自动切另一个 provider。
- `fake` 结果被用来声明 DeepSeek 或本地模型质量：证据越界。
- Dify 与 LangGraph 同时消费同一天任务并写同一个正式早报：停止其中一边。

完整操作见 [安装与执行手册](安装与执行手册.md)，节点映射见 [架构与契约](ARCHITECTURE.md)。

## 参考

- [Anthropic：Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
- [LangGraph：Workflows and agents](https://docs.langchain.com/oss/python/langgraph/workflows-agents)
- [LangChain：Agents / ReAct loop](https://docs.langchain.com/oss/python/langchain/agents)
- [OpenAI Agents SDK：Agent orchestration](https://openai.github.io/openai-agents-python/multi_agent/)
- [Microsoft：AI Agent Orchestration Patterns](https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/ai-agent-design-patterns)
- [Dify：Agent Strategy 是推理与工具循环](https://docs.dify.ai/en/develop-plugin/getting-started/choose-plugin-type)
