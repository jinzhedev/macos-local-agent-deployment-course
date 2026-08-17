# OrbStack 与 Dify 录制环境

本节用于培训、录制和 Dify 独立运行时。课程固定使用 Dify `1.16.1`；升级时另建环境验证，不在录制过程中直接覆盖。Dify 与 Agent Server / LangGraph 共享业务契约和公开合成样本，但分别拥有自己的 Run 与人工暂停状态。

## 三份 Workflow

| 文件                            | 默认用途                              | 本机额外服务                             |
| ------------------------------- | ------------------------------------- | ---------------------------------------- |
| `workflow.code-only.dsl.yml`    | Dify 主线：Code + DeepSeek + 一级审批 | 无宿主机业务服务；需要 DeepSeek 插件     |
| `workflow.double-check.dsl.yml` | 可选的两级审批对照                    | 无                                       |
| `workflow.dsl.yml`              | 演示 Dify 调用 macOS 工具             | `local-secretary`，监听 `127.0.0.1:8765` |

Code + DeepSeek 版是 Dify 运行时主线，与 LangGraph 的模型契约和一级 `review_brief` 对齐。`double-check` 与 HTTP 版是单独实验；不要把三份 Workflow 接成一条长期运行，也不要让 Dify 和 Agent Server 推进同一个业务 Run。

## 版本门

录制当天记录：

```bash
orb version
docker version
docker compose version
git -C <Dify 工作目录>/dify describe --tags --always
rg --version
```

把结果写入 `dify/comparison-results.md`，不要只写“最新版”。Dify 官方当前要求 Docker Compose `2.24.0` 或更高版本，课程实测版本见比较记录。

## 首次安装

1. 安装并启动 [OrbStack](https://orbstack.dev/)。
2. 在课程目录之外检出固定版本：

   ```bash
   cd <Dify 工作目录>
   git clone --branch 1.16.1 --depth 1 \
     https://github.com/langgenius/dify.git
   cd dify/docker
   cp .env.example .env
   chmod 600 .env
   ```

3. 第一次只允许本机访问，在 `docker/.env` 中设置：

   ```dotenv
   NEXT_PUBLIC_SOCKET_URL=ws://127.0.0.1:8080
   EXPOSE_NGINX_PORT=127.0.0.1:8080
   EXPOSE_NGINX_SSL_PORT=127.0.0.1:8443
   ```

4. 使用官方 Compose 启动，不把 Compose 副本提交到课程目录：

   ```bash
   orb start
   docker compose up -d
   docker compose ps
   curl -I http://127.0.0.1:8080
   ```

5. 打开 `http://127.0.0.1:8080/install` 初始化管理员，再登录 Dify。
6. 安装并配置 DeepSeek 插件，确认 `deepseek-v4-flash` 可选。
7. 导入 `workflow.code-only.dsl.yml`，用课程合成输入完成第一次 Test Run。

Dify 官方安装步骤和容器清单见 [Deploy Dify with Docker Compose](https://docs.dify.ai/en/self-host/deploy/quick-start/docker-compose)。

## Code + DeepSeek 一级审批版

在课程目录确认输入：

```bash
test -f data/synthetic/meeting-2026-08-14.md && echo "meeting: ok"
jq . data/synthetic/sample_info.json
```

Test Run 填写：

| 变量                  | 内容                                            |
| --------------------- | ----------------------------------------------- |
| `query`               | `用公开合成资料生成一份私有简报`                |
| `run_date`            | 当天日期，格式`YYYY-MM-DD`                      |
| `meeting_text`        | `meeting-2026-08-14.md` 的正文                  |
| `external_items_json` | `sample_info.json` 的完整 JSON 数组，包括方括号 |

`workflow.code-only.dsl.yml` 的业务主链是：

```text
标准化输入 → 准备 evidence_id 白名单 → DeepSeek 起草
  → 校验模型草稿 ──非法──> DeepSeek 修复一次 → 再校验
  → Human Input
人工审批 --approve--> Output（End）
人工审批 --edit-----> Output（End）
人工审批 --reject---> Stopped（End）
```

Human Input 包含 `selected_item_ids` 和 `review_comment`，动作结果引用自动提供的 `__action_id`。`selected_item_ids` 接受 `item-1,item-3` 或 JSON 字符串数组；留空表示全部条目。Dify 输出业务幂等键，但在没有外部持久化去重记录时，不把它写成跨 Run 的业务效果幂等。

DeepSeek 节点固定为 `deepseek-v4-flash`、temperature 0、max tokens 2048、thinking false。若要换模型，必须同时修改 LangGraph 配置和 Dify 两个 LLM 节点，并重新做对齐测试；不允许一边悄悄回退到其它模型。

`workflow.double-check.dsl.yml` 是已经导出的两级审批实验版本，保留作后续比较，不属于 Episode 00 必做安装和验收项。本次文档更新不要求重新导入验证。完整画布说明见 [安装与执行手册](../episodes/episode-00-local-model-deployment/安装与执行手册.md)。

## HTTP 工具对照版

只在需要对照 HTTP 工具时执行：

```bash
cd <课程材料目录>/macos-local-agent-deployment-course
uv run local-secretary serve --host 127.0.0.1 --port 8765
```

`uv run` 会从当前项目的 `pyproject.toml` 中找到：

```toml
[project.scripts]
local-secretary = "local_secretary.cli:main"
```

Dify 容器使用 `http://host.docker.internal:8765` 访问 macOS 服务。在 Dify 的 `docker/.env` 中只放行该域名：

```dotenv
SSRF_PROXY_ALLOW_PRIVATE_DOMAINS=host.docker.internal
```

修改后重建 SSRF Proxy：

```bash
docker compose up -d --no-deps --force-recreate ssrf_proxy
```

不要放开整个私网网段。导入 `workflow.dsl.yml` 后设置 `TOOL_BASE_URL=http://host.docker.internal:8765`。Dify 1.16.1 对应的已验证字段包括：DSL `version: 0.7.0`、环境变量 `{{#env.TOOL_BASE_URL#}}`，以及 UUID 形式的 `delivery_methods[].id`。

导出一次并比较差异；只有导出文件重新导入成功，才标记 DSL 往返通过。

## 家庭局域网入口

先在路由器为 Mac 设置 DHCP 地址保留，再修改 Dify 的 `docker/.env`：

```dotenv
DIFY_LAN_HOST=<Mac 局域网 IP>
DIFY_HTTP_PORT=8080

DIFY_PUBLIC_ORIGIN=http://${DIFY_LAN_HOST}:${DIFY_HTTP_PORT}
DIFY_SOCKET_ORIGIN=ws://${DIFY_LAN_HOST}:${DIFY_HTTP_PORT}

CONSOLE_API_URL=${DIFY_PUBLIC_ORIGIN}
CONSOLE_WEB_URL=${DIFY_PUBLIC_ORIGIN}
SERVICE_API_URL=${DIFY_PUBLIC_ORIGIN}
APP_API_URL=${DIFY_PUBLIC_ORIGIN}
APP_WEB_URL=${DIFY_PUBLIC_ORIGIN}
FILES_URL=${DIFY_PUBLIC_ORIGIN}
NEXT_PUBLIC_SOCKET_URL=${DIFY_SOCKET_ORIGIN}

EXPOSE_NGINX_PORT=0.0.0.0:${DIFY_HTTP_PORT}
EXPOSE_NGINX_SSL_PORT=127.0.0.1:8443
```

`0.0.0.0` 是监听地址，用户访问时使用真实局域网 IP。重新创建读取这些变量的服务：

```bash
docker compose up -d --force-recreate \
  nginx web api api_websocket worker worker_beat
```

验证：

```bash
docker compose ps
lsof -nP -iTCP:8080 -sTCP:LISTEN
curl -I http://127.0.0.1:8080
curl -I http://<Mac 局域网 IP>:8080
```

预期 Nginx 端口显示 `0.0.0.0:8080->80/tcp`，`lsof` 显示 `*:8080`。不要在路由器上把 `8080` 转发到公网。

## 发布和审批入口

Test Run 通过后执行“发布 → 发布更新”。普通用户从 Explore 或 Web App 启动 Run；Human Input 使用 `WebApp` 时，审批表单出现在同一运行页面。

Human Input 使用 `WebApp` 时，由启动 Run 的用户在同一运行页面完成审批。需要把审批交给另一个人时，再增加邮件、飞书通知或自定义前端，不通过工作区角色推断节点审批人。

## 启停

```bash
orb start
cd <Dify 工作目录>/dify/docker
docker compose up -d
docker compose ps
```

`init_permissions` 完成后显示 `Exited` 是预期行为，退出码应为 0：

```bash
docker inspect docker-init_permissions-1 \
  --format 'exit_code={{.State.ExitCode}} status={{.State.Status}}'
```

如果 OrbStack 恢复容器后 `http://127.0.0.1:8080` 返回 502，先让 Nginx 重新解析 Web 和 API 容器地址：

```bash
docker compose restart nginx
curl -I http://127.0.0.1:8080
```

画布停在“同步数据中”时检查 WebSocket 服务和 Nginx：

```bash
docker compose ps api_websocket nginx web api
docker compose logs --tail=100 api_websocket nginx
```

确认 `NEXT_PUBLIC_SOCKET_URL` 使用浏览器能访问的地址；修改 `.env` 后重新创建 `web`、`api_websocket` 和 `nginx`。

录制后：

```bash
docker compose stop
```

`stop` 保留容器和数据。清理前先确认 DSL、截图和实测记录已经导出；不要执行 `docker compose down -v` 删除数据库卷。

## 资源记录

分别记录空闲和运行一次工作流时的内存：

```bash
docker stats --no-stream
ps -axo pid,rss,command | rg 'mlx|local-secretary'
```

结果只代表当前 Mac、固定 Dify tag、固定模型和该批输入。
