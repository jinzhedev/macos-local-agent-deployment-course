# OrbStack 与 Dify 录制环境

这部分只在培训、录制和对照实验时启动。Local Chief of Staff、SQLite、MLX 模型和音频转写都原生运行在 macOS。

## 版本门

录制当天记录：

```bash
orb version
docker version
docker compose version
git -C private/dify describe --tags --always
```

把结果写入 `dify/comparison-results.md`，不要只写“最新版”。

## 安装顺序

1. 安装并启动 OrbStack。
2. 在忽略目录 `private/dify/` 检出 Dify 官方仓库的固定 tag。
3. 按该 tag 的 `.env.example` 创建本地 `.env`，不提交密钥。
4. 使用官方 `docker compose` 配置启动，不复制一份过时 Compose 到课程公开目录。
5. 等待 API、Web、Worker、Plugin Daemon 和依赖服务健康。
6. 导入 `workflow.dsl.yml`，逐项修正当前版本要求的节点字段。
7. 导出一次回课程目录并比较差异；只有重新导入成功后，才标记 DSL 验证通过。

## 启停

```bash
orb start
cd private/dify/docker
docker compose up -d
docker compose ps
```

录制后：

```bash
cd private/dify/docker
docker compose stop
```

`stop` 保留容器和数据，便于下一次实验；需要清理时先确认录制资产和 DSL 已导出。

## 资源记录

分别记录空闲和运行一次工作流时的内存：

```bash
docker stats --no-stream
ps -axo pid,rss,command | rg 'mlx|local-secretary'
```

结果只代表当前 Mac、固定 Dify tag、固定模型和该批输入。

