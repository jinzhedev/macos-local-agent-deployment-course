# Episode 01 架构与契约

## 状态所有权

| 对象 | LangGraph 路线 | Dify 路线 |
| --- | --- | --- |
| Assistant / App | Graph ID `supply_research` | App `Local Secretary / Supply Research` |
| Run 状态 | Agent Server Thread、Run、checkpoint | Dify Workflow Run、Loop variables |
| Plan | state.plan + state.plan_history | `research_loop.state_json` |
| 页面读取 | `PublicPageFetcher` | HTTP Request 节点 |
| 模型调用 | `Provider.complete_json` | 四个 Dify LLM 节点 |
| 最终报告 | `SupplyResearchReport` | `report_json` 的同名字段 |

两边不读取对方的 Run ID、计划状态或重试记录。`scripts/build_supply_bundle.py` 是无状态输入适配器，不是第三个运行时。

## LangGraph 节点

```text
validate_bundle
  → plan_research
      ├─ 无步骤 → compose_report
      └─ 有步骤 → execute_step → evaluate_progress
                                      ├─ continue → execute_step
                                      ├─ replan   → revise_plan → execute_step
                                      └─ finish / needs_review → compose_report
```

关键文件：

- `src/local_secretary/research/models.py`：共享输入、Plan、Evidence 和 Report schema。
- `src/local_secretary/research/bundle.py`：三源 HKB Markdown → bundle。
- `src/local_secretary/research/fetch.py`：公开页面 allowlist、SSRF 边界、超时与正文上限。
- `src/local_secretary/research/workflow.py`：Plan-and-Execute 图和 fake 基线。
- `src/local_secretary/supply_research_server.py`：Agent Server graph export。

## Dify 节点

```text
Start → 标准化并全量扫描 → Provider 路由
  ├─ fake → Fake 离线基线 → Fake Output
  └─ cloud/local → Planner → 校验并初始化 Plan
       → Loop(最多 8 步)
          → 取下一步 → HTTP → Executor → Evaluator/Replanner
          → 保存证据并修订 Plan → 更新循环状态
       → 收敛循环状态 → Report Writer → 校验最终报告 → Output
```

Dify DSL 不能在一次 Run 中动态替换 LLM provider。`provider_mode` 是审计字段；运行前必须把 Planner、Executor、Evaluator/Replanner、Report Writer 四个模型节点统一配置成选定的 cloud 或 local 模型。`fake` 有独立 Code 分支，不经过任何 LLM 节点。

## 计划修订不变量

1. `plan_version` 初始为 1，每次 replan 只增加 1。
2. `completed` 步骤和已生成 evidence 不删除、不重跑。
3. 新步骤只能引用输入 bundle 已有的 signal ID。
4. 未执行步骤最多保留到总计 8 步。
5. `revision_count >= max_revisions` 后，replan 请求改为 `needs_review`。
6. provider 失败不等于来源失败：前者终止 Run，后者作为 evidence 交给 Evaluator。

## Provider 边界

数据等级不参与 provider 路由。显式选择 `cloud` 表示操作者同意把本次模型节点的输入发送给所配置的云服务；选择 `local` 表示模型推理留在本机，但 HTTP 页面读取仍会访问外部站点。`fake` 不调用模型或网页。

代码中的 `ProviderRouter` 只调用选中的一个 adapter。`degraded_from` 保留为兼容字段，但新策略下始终为 `null`。
