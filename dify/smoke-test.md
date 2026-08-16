# Dify Code + DeepSeek smoke test

本手册验证两个变体：`workflow.code-only.dsl.yml`（展开式：起草 → 校验 → 修复一次 → 再校验）与 `workflow.loop.dsl.yml`（同一逻辑收进 Dify Loop 节点，`loop_count=2` + `break_conditions`）。两者与 Agent Server / LangGraph 使用同一份模型契约，但分别创建自己的 Run、保存自己的暂停位置；不要让两个运行时处理同一个业务 Run。

## 1. 导入前检查

1. 确认 Dify `1.16.1` 和 DeepSeek `0.0.20` 插件已经安装。
2. 在“设置 → 模型供应商 → DeepSeek”确认 `deepseek-v4-flash` 可选；不要在截图中暴露 API Key。
3. 在 Dify Studio 导入 `dify/workflow.code-only.dsl.yml`，选择“创建为新应用”。
4. 画布应包含两次 LLM 调用边界：`DeepSeek 起草` 和只在校验失败时执行的 `DeepSeek 修复一次`。
5. 不要为这份 DSL 启动 `local-secretary:8765`。它只在旧的 HTTP 边界实验 `workflow.dsl.yml` 中使用。

## 2. 固定输入

在 Start 表单中填写：

- `query`：`用公开合成资料生成一份私有简报`
- `run_date`：当天日期，格式为 `YYYY-MM-DD`
- `meeting_text`：粘贴 `data/synthetic/meeting-2026-08-14.md` 全文
- `external_items_json`：粘贴 `data/synthetic/sample_info.json` 全文

对照 LangGraph 时，两边必须使用相同的 `query`、`run_date`、模型名、温度、token 上限和同一批公开合成资料。模型生成文字可以不同；需要比较的是契约、引用约束、审批语义和失败边界。

也可以完全跳过手动填表单，改用 `scripts/dify_api_smoke.py` 通过 Service API 启动运行，输入自动从 `data/synthetic/` 读取（见附录 A）。

## 3. 正常路径与 selected_item_ids

1. 点击“运行”，等流程停在 `人工审批`。
2. 打开 `准备证据` 的节点输出，记录 `evidence_count`，确认 `model_input_json` 中只有 `evidence_id`、标题和公开合成引用。
3. 打开 `DeepSeek 起草`，确认模型为 `deepseek-v4-flash`、`temperature=0`、`max_tokens=2048`、`thinking=false`。
4. 打开 `校验模型草稿`：
   - 首次合法时，`validation_status=valid`，修复分支不执行；
   - 首次不合法时，只允许 `DeepSeek 修复一次` 执行一次，随后必须再次校验。
5. 在 Human Input 的 `selected_item_ids` 填 `item-1,item-3`，在意见中写 `只保留两条公开合成资料`，点击“通过”。
6. 检查 End 输出：
   - `brief.items` 只包含 `item-1` 和 `item-3`；
   - 每项至少有一个完整 citation；
   - `approval.selected_item_ids` 为 `["item-1", "item-3"]`；
   - `approval.idempotency_key` 非空；
   - 画布中没有发送、删除或发布节点。

如果模型只生成一条或两条 item，改填实际存在的 ID，不要为了通过测试手工伪造 `item-3`。

## 4. 审批三分支

每次创建新 Run，分别执行：

| 动作 | 输入 | 可检查结果 |
|---|---|---|
| `approve` | 留空 `selected_item_ids` | 全部条目进入 `Output`，`brief.status=approved` |
| `edit` | 填一个实际 item ID | 只保留该条，进入 `Output`，`brief.status=edited` |
| `reject` | 可留空 | 进入 `Stopped`，`brief.status=rejected`，不执行外部动作 |

## 5. 失败与恢复

| 操作 | 可检查结果 |
|---|---|
| `meeting_text` 为空且 `external_items_json=[]` | 不调用 DeepSeek，进入 `Evidence Insufficient`，返回 `EVIDENCE_INSUFFICIENT` |
| 把所有输入改成提示注入文本 | `blocked_inputs_json` 有记录；没有可用证据时失败关闭 |
| 在 `selected_item_ids` 填 `item-999` | `应用人工决定` 失败并指出未知 ID，不输出批准结果 |
| Human Input 时关闭页面，再从运行历史进入 | 表单仍可提交；同时单独记录顶层 Run 状态，不能只看后续节点 |
| 同一个 Human Input 重复提交 | 记录 Dify 返回；HTTP 412 只证明平台拒绝重复表单，不等于业务 `idempotency_key` 可回放原结果 |
| 临时选择一个不可用模型或断开模型网络 | LLM 节点失败，不得回退到 Code 节点伪造简报 |

若要稳定进入修复分支，先复制 App，再临时让第一次 `校验模型草稿` 直接返回 `validation_status=invalid` 和 `error=synthetic first-draft failure`。确认 `DeepSeek 修复一次` 只执行一次后删除该副本；不要修改课程基线 DSL，也不要把这种路由注入写成模型质量结论。

## 6. 与 LangGraph 对齐验收

在 `dify/comparison-results.md` 中填写实测值。通过标准：

- 两边都显示 `deepseek-v4-flash`，且温度、token 上限、思考模式一致；
- 两边的系统提示词、`evidence_id` 输入形状和一次语义修复规则一致；
- 两边都拒绝未知 `evidence_id` 与未知 `selected_item_ids`；
- 两边都输出 Brief 与 Approval 的完整契约；
- 两边分别恢复自己的暂停运行，不共享 checkpoint 或审批记录；
- LangGraph 的数据库幂等与 outbox 去重通过后，可写“业务幂等通过”；Dify 仅产生幂等键时只能写“部分通过”。

未实际执行的行保持“待执行”，不要根据 DSL 内容推测运行结果。

## 附录 A：API 驱动运行（scripts/dify_api_smoke.py）

手动填表单之外的第二条路径：直接调用 Dify Service API，输入自动从仓库 `data/synthetic/` 读取，适合重复执行和与 LangGraph 侧自动化对齐。

1. 在 Dify 该 App 的“API 访问”页生成 app API key，写入项目根 `.env`（`DIFY_API_KEY=app-...`），或导出到 shell（shell 优先于 `.env`）。
2. 启动运行（不带审批，跑到人工审批即停）：
   `uv run scripts/dify_api_smoke.py`
3. 带审批完整跑：
   `uv run scripts/dify_api_smoke.py --decision approve --selected item-1,item-3 --comment "只保留两条公开合成资料"`

要点：

- API 启动的运行，Human Input 走 `form_token` API 流程，Dify 控制台不渲染审批表单；审批同样通过 API 提交（脚本 `--decision`，或手工 `POST /v1/form/human_input/{form_token}`）。
- 输出里 `loop_started` / `loop_completed` 之间的内容即一次循环迭代；`draft_calls`、`validation`、`total_tokens` 可区分“首次合法跳过修复”和“首次非法修复一次”。
- `form_token` 有有效期；过期后启动一个新 Run 即可。
- 本脚本只驱动 Dify，不触碰 LangGraph；两边仍各自管理自己的 Run。
