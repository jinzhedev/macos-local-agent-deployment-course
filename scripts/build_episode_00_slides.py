from __future__ import annotations

from pathlib import Path

from build_slides import (
    answers_slide,
    new_deck,
    process_slide,
    quiz_slide,
    save,
    table_slide,
    title_slide,
    two_column_slide,
)
from pptx import Presentation

ROOT = Path(__file__).parents[1]
EPISODE = ROOT / "episodes/episode-00-local-model-deployment"
DECK_PATH = EPISODE / "ppt/episode-00-macOS私有Agent稳定运行-学员版.pptx"


def operations_deck() -> Presentation:
    prs = new_deck("Episode 00 / 把私有 Agent 跑稳", "macOS 私有 Agent")
    title_slide(
        prs,
        "EPISODE 00",
        "把私有 Agent 跑稳\n而不是再造运行时",
        "复用 Agent Server、Chat UI、Inbox 与 Phoenix；保留业务 graph、审批语义和数据边界。",
        "现场走通 DeepSeek、Thread/Run、Cron、审批与重启恢复；长期部署只选一个运行时。",
    )
    quiz_slide(
        prs,
        "00.0",
        [
            "LangGraph graph 和 Agent Server 是否是同一个东西？",
            "业务 SQLite 是否还要保存工作流当前节点？",
            "看到 DeepSeek，是否可以直接判断数据会离开 Mac？",
            "每天 08:00 生成简报，优先选 Cron 还是 Webhook？",
            "GitHub push 到达后立即分析，优先选 Cron 还是 Webhook？",
        ],
        1,
    )
    quiz_slide(
        prs,
        "00.0",
        [
            "`/ok` 成功，是否已经证明业务 graph 和模型都可用？",
            "`langgraph dev` 能保存 Thread，是否就适合长期生产？",
            "Agent Server 重启后，审批中的任务是否一定丢失？",
            "swap 很大，是否必须立即重启 Mac？",
            "Dify、通用 FastAPI 和 Agent Server 是否应该串成三层运行时？",
        ],
        6,
    )
    two_column_slide(
        prs,
        "00.1",
        "六层架构，只留一个状态所有者",
        "入口、运行时、业务、数据、模型服务、模型不要混成一层",
        "运行时拥有",
        [
            "Assistant / Thread / Run",
            "Cron / Store / checkpoint",
            "API、stream 与通用恢复",
            "Agent Server 或 Dify 二选一",
        ],
        "业务拥有",
        image_path=EPISODE / "recording/opening-diagram.png",
        callout="业务 SQLite 保存来源、候选、审批与 outbox，不复制当前节点。",
    )
    table_slide(
        prs,
        "00.2",
        "复用什么，自己写什么",
        "稳定来自少维护一套通用运行时",
        ["能力", "选择", "理由"],
        [
            ["对话与 Thread", "Agent Chat UI + Agent Server", "不再写聊天后台与运行列表"],
            ["人工中断", "Agent Inbox", "启用 accept / edit / ignore"],
            ["调试", "Studio（P0）", "查看 graph、state 与 stream"],
            ["观测与 Eval", "Phoenix", "Trace、数据集、实验"],
            ["业务差异", "自己写", "来源、审批语义、Provider、幂等与评测"],
        ],
        "自建只限必须验签和转换 payload 的很薄 domain route。",
    )
    process_slide(
        prs,
        "00.3",
        "一次任务的资源关系",
        "先找资源，再判断重启后该查什么",
        [
            ("Assistant", "graph 配置\n可复用"),
            ("Thread", "对话与状态\n可继续"),
            ("Run", "一次执行\n可排队"),
            ("Interrupt", "等待人工\n保存 checkpoint"),
            ("Command", "接受/编辑\n继续同一任务"),
        ],
        ["新建 Thread 冒充恢复", "业务库复制当前节点", "interrupt 前写非幂等副作用"],
    )
    table_slide(
        prs,
        "00.4",
        "Agent Server 与 Dify：长期二选一",
        "两条完整路线，不叠成三层运行时",
        ["判断", "Agent Server", "Dify"],
        [
            ["适合", "保留现有 LangGraph graph", "更重视可视化管理"],
            ["状态所有者", "Agent Server", "Dify"],
            ["长期依赖", "Postgres + Redis + 许可", "完整 Compose 容器集合"],
            ["审批入口", "Agent Inbox", "Dify 内置能力 / 小扩展"],
            ["禁止组合", "Dify → 通用 FastAPI → Agent Server", "同一任务出现多个 Run"],
        ],
        "P0 先验证现有 graph；超出停止条件再转 Dify。",
    )
    table_slide(
        prs,
        "00.5",
        "P0 本机拓扑与端口",
        "端口可改；状态位置比端口更重要",
        ["组件", "常见端口", "职责", "停止后"],
        [
            ["Agent Server", "2024", "Thread / Run / Cron", "所有入口暂停"],
            ["Chat UI", "3000", "日常对话", "Server 可继续"],
            ["Phoenix", "6006", "Trace / Eval", "主业务按策略继续"],
            ["Ollama", "11434", "本地模型服务", "本地推理失败"],
            ["DeepSeek API", "云端", "云端推理", "本机无进程可重启"],
        ],
        "Studio 是开发调试入口，不是严格离线的日常 UI。",
    )
    process_slide(
        prs,
        "00.6",
        "手动启动：从进程到业务链",
        "不要一上来就装常驻服务",
        [
            ("安装", "uv sync\n锁定依赖"),
            ("启动", "langgraph dev\n127.0.0.1:2024"),
            ("进程", "GET /ok\nServer 回应"),
            ("图", "assistants/search\n找到 graph"),
            ("业务", "Thread + Run\n到达 interrupt"),
        ],
        ["旧版 API 警告", "blocking I/O 警告", "打开 .env 录屏", "把 dev 写成生产"],
    )
    table_slide(
        prs,
        "00.7",
        "四个界面，连接同一个 Server",
        "每个界面只承担一类工作",
        ["工具", "用来做什么", "P0 检查"],
        [
            ["Agent Chat UI", "消息、Thread 继续、结果", "messages schema 与连接参数"],
            ["Agent Inbox", "审批队列", "三种响应 + respond 隐藏"],
            ["Studio", "graph/state/stream 调试", "网络与隐私边界"],
            ["Phoenix", "Trace、数据集、Eval", "脱敏、遥测、工作目录"],
            ["业务 SQLite", "来源、候选、outbox", "不保存第二份 checkpoint"],
        ],
        "Inbox 的旧 Python 示例已归档：README 不能代替真实联调。",
    )
    table_slide(
        prs,
        "00.8",
        "Ollama、本地模型与 DeepSeek",
        "判断数据位置，要看实际进程和 URL",
        ["路径", "推理位置", "本机重启什么"],
        [
            ["Agent Server → Ollama → Qwen", "Mac", "Ollama / 模型服务"],
            ["Agent Server → Ollama → DeepSeek 权重", "Mac", "Ollama / 模型服务"],
            ["Agent Server → MLX → 本地模型", "Mac", "MLX 服务"],
            ["Agent Server → api.deepseek.com", "云端", "没有本机 DeepSeek 进程"],
            ["Dify → Ollama 或 DeepSeek API", "取决于端点", "按失败层处理"],
        ],
        "移动硬盘 可放权重；业务数据库留内置盘。盘速不会增加统一内存。",
    )
    table_slide(
        prs,
        "00.9",
        "Cron 还是 Webhook",
        "先看事件来源，再看延迟和补偿",
        ["方式", "适合", "必要条件"],
        [
            ["手动", "首次导入、回填、重建、高风险动作", "本人决定开始"],
            ["Cron", "日报、RSS、索引、备份、清理", "显式时区；先禁用创建"],
            ["Webhook", "push、表单、同步完成、外部回调", "来源签名 + 事件 ID + 重试规则"],
            ["很薄的 route", "第三方 payload 必须验签与转换", "不建第二份 Run 表"],
        ],
        "Cron 总是写 timezone: Asia/Shanghai；调试任务验证后删除。",
    )
    table_slide(
        prs,
        "00.10",
        "三层健康检查",
        "进程活着、graph 加载、业务可用是三件事",
        ["检查", "证明什么", "不能证明什么"],
        [
            ["GET /ok", "Agent Server 能回应", "graph 与模型可用"],
            ["POST /assistants/search", "local_secretary 已加载", "一次业务 Run 成功"],
            ["Thread + Run + state", "业务图、Provider、interrupt", "长期稳定"],
            ["Ollama /api/tags", "本地模型服务回应", "模型质量与内存余量"],
            ["受控 DeepSeek Run", "当前云端路径可用", "私有数据可发送"],
        ],
        "复用 Server API，不再平行实现 /healthz 和 /readyz。",
    )
    table_slide(
        prs,
        "00.11",
        "哪一层坏了，就重启哪一层",
        "重启之前先读状态和日志",
        ["失败层", "先看", "动作"],
        [
            ["Chat UI / Inbox", "浏览器与 UI 日志", "重启 UI，不碰业务 Run"],
            ["Agent Server", "/ok、Server 日志、依赖", "按部署形态重启"],
            ["Postgres / Redis", "连接与持久状态", "先恢复依赖，再恢复 Server"],
            ["Ollama / MLX", "端口、盘、内存、模型日志", "修资源后重启模型服务"],
            ["DeepSeek API", "网络、凭据、429、供应商", "有限重试或等待"],
        ],
        "swap 大先停模型并看 memory pressure；通常不必立即重启 Mac。",
    )
    process_slide(
        prs,
        "00.12",
        "Thread、interrupt 与重启恢复",
        "进程恢复和任务恢复分别验收",
        [
            ("暂停", "Run 停在\nreview_brief"),
            ("记录", "thread_id +\ncheckpoint"),
            ("重启", "停止并启动\nAgent Server"),
            ("查询", "读取原 Thread\ninterrupt 仍在"),
            ("继续", "Accept + 重复\neffect_count=1"),
        ],
        ["新建 Thread", "丢失原 checkpoint", "重复写 outbox", "只检查新 PID"],
    )
    table_slide(
        prs,
        "00.13",
        "Phoenix、数据边界与许可",
        "本地观测也要说明采集和外部连接",
        ["项目", "本集要求", "边界"],
        [
            ["部署", "本机 6006 + 固定工作目录", "观测失败不阻塞主业务"],
            ["遥测", "PHOENIX_TELEMETRY_ENABLED=false", "录制前检查实际配置"],
            ["Trace", "节点、模型、错误、延迟", "不采集 API Key 与私人全文"],
            ["许可", "Elastic License 2.0", "称“源码可用、自托管”"],
            ["Studio", "只用于 P0 调试", "不是严格离线界面"],
        ],
        "使用 DeepSeek API 时，请求正文离开 Mac；不要写成全本地路径。",
    )
    table_slide(
        prs,
        "00.14",
        "dev、up、standalone、Dify",
        "能启动不等于适合长期运行",
        ["形态", "用途", "长期边界"],
        [
            ["langgraph dev", "P0 开发与集成", "不是生产服务"],
            ["langgraph up", "Docker 生产形态验证", "不绕过生产许可"],
            ["standalone Agent Server", "长期 LangGraph 路线", "许可 + Postgres + Redis"],
            ["Dify 自托管", "长期可视化路线", "完整 Compose；Dify 拥有状态"],
            ["旧 FastAPI + launchd", "运行时机制实验", "不再是部署主线"],
        ],
        "一个用户也需要明确许可、备份、恢复和升级边界。",
    )
    two_column_slide(
        prs,
        "00.15",
        "一天 P0 与停止条件",
        "通过后才进入长期运行时选型",
        "必须通过",
        [
            "Chat UI 创建并继续 Thread",
            "Inbox 三种响应；respond 隐藏",
            "DeepSeek + 至少一个本地 Provider",
            "Phoenix Trace 脱敏",
            "Cron 时区与重启恢复",
        ],
        "立即停止",
        [
            "改动超过三分之一业务 graph",
            "审批 UI 仍需大规模自建",
            "多个运行时保存同一任务",
            "私有数据静默转云端",
            "把单次 smoke 写成长期稳定",
        ],
        callout=(
            "P0 结果：Agent Server 核心链已过；Chat UI、Inbox 全响应、"
            "Phoenix 与长期形态待执行。"
        ),
    )
    answers_slide(
        prs,
        "00.A",
        "课前测试答案 1—5",
        [
            ("A1 否", "graph 是业务编排；Agent Server 提供通用运行资源与 API。"),
            ("A2 否", "业务库保存领域状态，不复制工作流当前节点。"),
            ("A3 否", "本地 DeepSeek 权重可由 Ollama 加载；云端 API 才离开 Mac。"),
            ("A4 Cron", "固定时间运行，显式设置 Asia/Shanghai。"),
            ("A5 Webhook", "外部事件不定时到达，且需要低延迟。"),
        ],
    )
    answers_slide(
        prs,
        "00.A",
        "课前测试答案 6—10",
        [
            ("A6 否", "还要搜索 Assistant，并创建一次真实 Thread/Run。"),
            ("A7 否", "dev 明确用于开发与测试；长期形态另选。"),
            ("A8 不一定", "持久 checkpoint 与原 Thread 可让任务继续。"),
            ("A9 否", "先停模型并观察 memory pressure；重启不是容量方案。"),
            ("A10 否", "同一任务只能有一个运行时状态所有者。"),
        ],
    )
    return prs


def main() -> None:
    deck = operations_deck()
    save(deck, DECK_PATH)
    print(f"wrote {DECK_PATH.relative_to(ROOT)}: {len(deck.slides)} slides")


if __name__ == "__main__":
    main()
