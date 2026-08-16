# macOS 本地运行资产

## 两条运行时

Episode 00 的 A 路线使用 Agent Server：

```bash
uv sync --frozen --extra agent-server --extra dev
uv run langgraph dev --no-browser --host 127.0.0.1 --port 2024
```

P0 由本人手动启动并保留前台日志。不要把 `langgraph dev` 注册为长期 `launchd` 服务；它会明确提示自己只用于开发和测试。

B 路线使用 OrbStack 与 Dify Compose，导入 `dify/workflow.code-only.dsl.yml`。两边使用同一 contract 与公开合成样本，但各自保存 Run；不要把两套服务串联起来。

## 健康与业务检查

```bash
curl -fsS http://127.0.0.1:2024/ok
curl -fsS http://127.0.0.1:2024/assistants/search \
  -H 'content-type: application/json' \
  -d '{"limit": 10}'
```

- `/ok`：Agent Server 能回应。
- Assistant 搜索：`local_secretary` graph 已加载。
- Thread/Run smoke：Provider、业务图、interrupt 与 checkpoint 可用。

本地模型另行探测：Ollama 使用 `/api/tags`；MLX 使用实际模型服务端点。DeepSeek API 没有本机进程可检查或重启。

## 长期运行的任务级选择

### standalone Agent Server

先确认生产许可，再使用官方 standalone 部署形态。Postgres、Redis、Agent Server 和 UI 由容器 restart policy 管理；`launchd` 只在确有需要时管理容器运行时或本机辅助 UI。

### Dify

按 Dify 官方 Compose 管理完整容器集合。Dify 成为分配给它的任务的唯一 Run/checkpoint 所有者，不再经过旧 FastAPI 和 Agent Server。

详细比较见 [本地部署方案](../LOCAL-DEPLOYMENT-PLAN.md)。

## Cron 与 Webhook

每日简报、RSS 轮询、夜间索引、备份与清理使用选定运行时的 Cron/Trigger。Agent Server Cron 创建时显式设置 `timezone: Asia/Shanghai`，先禁用创建、检查后再启用。

GitHub push、表单提交和同步完成等真实事件才接 Webhook。Agent Server 已有 Runs API 和完成回调；只有第三方签名验证和专有 payload 转换需要一条很薄的 custom route。该 route 不维护第二份 Run 表。

## 旧 launchd 实验

`infra/launchd/` 中的两份 plist 和脚本属于上一版自建 FastAPI 运行时实验：

- schedule：运行 `daily_runner.py` 后退出；
- web：让旧 Web 服务常驻并提供旧健康端点和 Webhook。

它们保留用于讲解 `StartCalendarInterval`、`KeepAlive` 和幂等机制，不是当前安装入口。不要执行 `agentctl.sh install all` 部署 Episode 00。

## Phoenix

Phoenix 是当前观测方向，默认端口 `6006`。启动时明确工作目录并关闭遥测：

```bash
export PHOENIX_TELEMETRY_ENABLED=false
export PHOENIX_WORKING_DIR="$PWD/runtime/phoenix"
uv run --extra observability phoenix serve
```

Agent 的 `.env` 设置：

```dotenv
LOCAL_SECRETARY_OTLP_ENDPOINT=http://127.0.0.1:6006/v1/traces
```

现有 `infra/observability/` OpenTelemetry Collector 只作为旧 JSON/OTLP 实验保留。迁移到 Phoenix 后，应避免让两条采集链重复记录同一 span。

## 移动硬盘 与 swap

模型权重和可重建缓存可以放 `/Volumes/<model-volume>`；数据库、审批记录和密钥留在内置盘。盘断开时停止本地 Provider，不自动转云端。

swap 大时先停止 Ollama/MLX 和异常进程，等待系统回收，再执行 `memory_pressure` 或查看 Activity Monitor。只有压力持续异常或系统失去响应时才重启。模型过大、上下文过长或并发过高时，换小模型或降低负载。
