# Episode 00 Provider 运行手册

本手册对应 v0.3 的 Episode 00。Fake、本地 Qwen 和云端 API 共用业务输入输出 schema，但分别实现请求参数、健康检查、错误转换和指标采集。

## 当前锁定值

- 本地模型：`mlx-community/Qwen3.5-9B-4bit`
- 本地服务：`mlx-vlm==0.6.13`
- 模型 revision：`8b2b98c00a6b4d291155e4890773ca8f769aee53`
- 本地端点：`http://127.0.0.1:8081/v1`
- 并发：1
- KV 上限：4096
- 单次输出上限：512 tokens

模型仓库约 5.97 GB。仓库大小、revision 和服务版本是外部事实；本机速度、资源与任务质量只引用本次运行报告。

## 1. 离线控制面

```bash
uv sync --frozen --extra dev --extra local-model
uv run pytest tests/test_provider_adapters.py tests/test_provider_routing.py
uv run python episodes/episode-00-local-model-deployment/run_demo.py
uv run local-secretary eval
```

离线通过表示：Local 与 Cloud 请求字段已分开；私有输入不会在 Local 失败后调用 Cloud；公开输入可以按白名单错误降级；Fake 工作流与模型服务解耦。它不证明真实模型质量。

## 2. 本地 Qwen

### 资源预检

```bash
uv run python scripts/local_model/preflight.py
```

预检同时检查 Apple Silicon、24GB 内存档、模型缓存盘空间和启动前 swap。任一项失败都停止加载。

### 启动服务

```bash
./scripts/local_model/serve_qwen.sh
```

服务只监听 `127.0.0.1`。不要为了手机访问直接改成 `0.0.0.0`；需要远程访问时先补认证、网络边界和访问记录。

### Doctor、Eval 与稳态

新终端：

```bash
export LOCAL_SECRETARY_PROVIDER=local
export LOCAL_SECRETARY_MODEL=mlx-community/Qwen3.5-9B-4bit
export LOCAL_SECRETARY_MODEL_BASE_URL=http://127.0.0.1:8081/v1
export LOCAL_SECRETARY_MODEL_API_KEY=local

uv run local-secretary model-doctor
uv run local-secretary provider-eval --output private/model-runs/local-eval.json
uv run python scripts/local_model/endurance.py --minutes 30
```

- `model-doctor`：端点、模型 ID、严格 JSON、TTFT 与单次吞吐。
- `provider-eval`：12 项公开合成任务的 schema、业务检查和工具选择。
- `endurance.py`：30 分钟吞吐变化与资源曲线。

三份报告不能互相替代。

## 3. 云端 API

本课不锁定云厂商。端点需要提供课程使用的 Chat Completions 兼容字段和 JSON mode。先根据供应商官方文档确认模型名、base URL、token 字段、限流规则和价格。

```bash
export LOCAL_SECRETARY_PROVIDER=cloud
export LOCAL_SECRETARY_CLOUD_MODEL=<cloud-model-id>
export LOCAL_SECRETARY_CLOUD_BASE_URL=<https://provider.example/v1>
export LOCAL_SECRETARY_CLOUD_API_KEY=<read-from-secret-store>
export LOCAL_SECRETARY_CLOUD_TIMEOUT_SECONDS=90

# 可选：只有输入当前价格后才估算成本
export LOCAL_SECRETARY_CLOUD_INPUT_PRICE_PER_MILLION=<usd>
export LOCAL_SECRETARY_CLOUD_OUTPUT_PRICE_PER_MILLION=<usd>

uv run local-secretary provider-eval --output private/model-runs/cloud-eval.json
```

不要把密钥直接写入脚本、README、PPT、录屏命令或运行报告。价格变量为空时，`estimated_cost_usd` 保持 `null`。

Cloud adapter 不发送本地专有的 `enable_thinking`。供应商需要其它参数时，在独立 adapter 中加入，并增加请求体测试。

## 4. fallback 规则

| 场景                                       | 结果                                   |
| ------------------------------------------ | -------------------------------------- |
| Private + Local timeout / unavailable      | 停止，`private_data_stays_local`       |
| Public + Cloud 429 / timeout / unavailable | 可转已通过同一 Eval 的 Local           |
| Public + Local unavailable                 | 配置允许时可转 Cloud                   |
| 401 / 403                                  | 停止并修复凭据                         |
| 非法 JSON 或业务 schema 失败               | 格式修复最多一次，不用换 Provider 掩盖 |
| Fake 出现在真实运行配置                    | 配置错误，停止                         |

每次 attempt 记录 Provider、模型、耗时、错误类型和停止原因。成功降级还要记录 `degraded_from`。

## 5. 停止条件

- 启动前 swap 不低于 2 GB；
- 本地平均生成速度低于 8 tok/s；
- 本地 Eval 期间 swap 增长达到 2 GB；
- 12 项存在 schema 或关键检查失败；
- 两项工具任务未全部通过；
- 30 分钟吞吐下降超过 25%；
- 私有输入调用了 Cloud；
- 真实 Provider、模型、输入版本或错误类型没有进入报告。

短测通过不代表稳态通过。30 分钟未执行时，release gate 保持 `null`。

## 常见失败

| 现象                         | 检查                         | 动作                                  |
| ---------------------------- | ---------------------------- | ------------------------------------- |
| 首次启动很久无响应           | 缓存是否仍在下载             | 等待单一下载进程，不重复启动          |
| 预检只有 swap 失败           | 系统运行时长和重型应用       | 关闭应用或重启，再跑预检              |
| `/health` 可用但 Doctor 失败 | 模型 ID、JSON mode、服务日志 | 保留 Doctor 报告，修复后重跑          |
| Cloud 返回 429               | 错误类型和数据等级           | Public 可降级；Private 不应调用 Cloud |
| Cloud 返回未知参数           | 请求体是否混入本地字段       | 检查 Cloud adapter 与 contract test   |
| 成本为`null`                 | 当前价格是否已配置           | 使用官方当前价格；不要填估计值        |
| 引用了不存在的 evidence ID   | 业务校验                     | 整份草稿失败，不补造 Citation         |

## 公开证据边界

- 合成任务、模型 ID、版本和整理后的指标可以公开。
- 真实资料、用户名、缓存绝对路径、API Key、供应商账号与完整响应头不公开。
- Offline、Local、Cloud、Endurance 四层分别标记通过、失败或未验证。
- 本地单机仍是单点；Episode 00 不证明 7 天调度、睡眠恢复和备份恢复。

官方资料见 [REFERENCES.md](REFERENCES.md)。
