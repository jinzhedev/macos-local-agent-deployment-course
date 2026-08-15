from __future__ import annotations

from pathlib import Path

from build_slides import (
    BLUE,
    CYAN,
    DARK,
    MINT,
    OUTLINE,
    PALE,
    RED,
    add_text,
    answers_slide,
    new_deck,
    process_slide,
    quiz_slide,
    rounded_panel,
    save,
    table_slide,
    title_slide,
    two_column_slide,
)
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches

ROOT = Path(__file__).parents[1]
PRODUCTION = ROOT.parent / "agent-production-engineering-course"


def _archived_local_model_deck() -> Presentation:
    prs = new_deck("Episode 00 / 24GB Mac 本地模型", "macOS 本地 Agent 部署课程")
    title_slide(
        prs,
        "EPISODE 00",
        "24GB Mac 本地模型部署\n与真实模型 Eval",
        "Qwen3.5-9B 4-bit 从资源预检、OpenAI-compatible server 到 Agent 证据约束主链",
        "能用真实模型跑 12 项任务、报告 TTFT / tok/s / swap，并让简报停在 HITL。",
    )
    quiz_slide(
        prs,
        "00.0",
        [
            "模型权重能装进 24GB，是否就适合常驻工作秘书？",
            "`/health` 返回 200，能否证明模型生成正确 JSON？",
            "真实模型 eval 和离线 pytest 分别证明什么？",
            "为什么服务只绑定 127.0.0.1？",
            "模型生成引用路径，程序可以直接信任吗？",
        ],
        1,
    )
    quiz_slide(
        prs,
        "00.0",
        [
            "TTFT、tok/s 和总延迟分别回答什么问题？",
            "短测 12/12 通过，能否声称 30 分钟稳定？",
            "结构错误应该无限重试直到成功吗？",
            "默认 9B 与按需 26B 的决策依据是什么？",
            "录屏能否展示真实会议、缓存绝对路径和环境变量？",
        ],
        6,
    )
    two_column_slide(
        prs,
        "00.1",
        "先构造完整证据链",
        "部署完成需要模型进入可测试业务节点",
        "六个可见关口",
        [
            "硬件与磁盘预检",
            "锁定模型、量化和服务版本",
            "localhost 健康与严格 JSON probe",
            "12 项公开合成任务",
            "证据 ID 约束的简报起草",
            "HITL 与失败记录",
        ],
        "部署到 Agent",
        image_path=ROOT
        / "episodes/episode-00-local-model-deployment/recording/opening-diagram.png",
        callout="每一关产生不同证据；不能用后一张漂亮截图替代前面的检查。",
    )
    table_slide(
        prs,
        "00.2",
        "24GB 的预算不是 24GB 权重",
        "模型必须与操作系统、浏览器、录屏和 Agent 运行时共存",
        ["预算项", "为什么需要", "课程策略"],
        [
            ["量化权重", "常驻基础占用", "Qwen3.5-9B 4-bit，仓库权重约 5.95GB"],
            ["KV cache", "随上下文和并发增长", "max-kv-size=4096，单并发"],
            ["系统与 Python", "MLX、Tokenizer、SQLite、服务", "不与第二个重型模型并存"],
            ["浏览器与录屏", "B 站制作的真实工作负载", "预留统一内存，观察 pressure"],
            ["磁盘余量", "权重、依赖、报告和临时文件", "启动前至少 12GB，实机应保留更多"],
            ["swap", "内存不足的延迟放大器", "相对启动前增长持续超过 2GB 就停止"],
        ],
        "“能加载”只说明格式兼容；常驻资格由真实任务和资源曲线决定。",
    )
    table_slide(
        prs,
        "00.3",
        "模型梯队：小模型常驻，重模型按需",
        "候选不是结论，必须用同一任务集复测",
        ["角色", "候选", "本次处理", "升级条件"],
        [
            ["默认常驻", "Qwen3.5-9B 4-bit", "实际下载、doctor、12 项 eval", "满足速度、准确、swap、稳态门"],
            ["重型对照", "Gemma 4 26B-A4B 4-bit", "不默认下载，不并行运行", "质量收益 >15%，且速度 ≥4 tok/s"],
            ["多模态备选", "Gemma 4 12B", "只在图像任务成为主需求时测", "图像任务集有独立增益"],
            ["候选观察", "Qwen3.6-27B / Muse Glimmer", "不写成已验证", "模型、转换与服务版本成熟"],
        ],
        "课程默认值服务于 24GB 日常使用，不是通用模型排行榜。",
    )
    process_slide(
        prs,
        "00.4",
        "服务启动前后分五步",
        "先收集基线，再让下载与推理发生",
        [
            ("Preflight", "arm64 / 24GB / disk / swap"),
            ("Sync", "锁定 mlx-vlm 0.6.13"),
            ("Serve", "localhost / 1 seq / 4096 KV"),
            ("Doctor", "health + JSON + TTFT + tok/s"),
            ("Eval", "12 tasks + resource delta"),
        ],
        ["多开服务", "模型 ID 漂移", "下载未完成", "内存压力", "短测冒充稳态"],
    )
    two_column_slide(
        prs,
        "00.5",
        "启动参数就是资源策略",
        "不用默认 0.0.0.0，也不允许无界并发和上下文",
        "参数含义",
        [
            "--model 固定模型仓库",
            "--host 127.0.0.1 不暴露局域网",
            "--max-num-seqs 1 控制峰值",
            "--max-kv-size 4096 限制上下文缓存",
            "thinking 默认关闭，减少无法预测的 token 消耗",
        ],
        "可复制命令",
        code="uv run --extra local-model mlx_vlm.server \\\n+  --model mlx-community/Qwen3.5-9B-4bit \\\n+  --host 127.0.0.1 --port 8081 \\\n+  --max-tokens 512 \\\n+  --max-kv-size 4096 \\\n+  --max-num-seqs 1",
        callout="首次启动下载约 5.95GB；下载完成不等于 eval 已通过。",
    )
    table_slide(
        prs,
        "00.6",
        "Model Doctor 拆成四个检查",
        "健康、加载、生成和性能不能合成一个绿色勾",
        ["检查", "请求", "通过条件", "失败含义"],
        [
            ["Endpoint", "GET /health", "HTTP 成功", "服务未启动或端口错误"],
            ["Model", "loaded_model", "与锁定 ID 一致", "加载了别的模型或懒加载未完成"],
            ["Schema", "流式 JSON probe", "对象完全匹配", "模板/structured output 不兼容"],
            ["Latency", "首个非空 delta", "记录 TTFT", "预填充、加载或系统压力高"],
            ["Throughput", "terminal timings", "记录 tok/s", "解码速度不足以交互"],
            ["Resources", "前后 snapshot", "swap 增长受控", "统一内存不足或多开任务"],
        ],
        "Doctor 是最小连通性证据，不替代业务 eval。",
    )
    two_column_slide(
        prs,
        "00.7",
        "真实模型进入同一条 Agent 主链",
        "FakeProvider 保留离线回归；openai-compatible 才启用 Qwen",
        "控制面不交给模型",
        [
            "检索只返回 current evidence",
            "每段证据分配 evidence-1…8",
            "模型只起草 category/title/summary/action",
            "程序校验 ID 并映射 Citation",
            "未知 ID 或结构错误只修复一次",
            "仍然停在人工审批",
        ],
        "证据约束路径",
        image_path=ROOT
        / "episodes/episode-00-local-model-deployment/recording/flow-diagram.png",
        callout="模型没有写 locator 的权限；引用完整性由确定性代码兜底。",
    )
    two_column_slide(
        prs,
        "00.8",
        "JSON 结构只是第一层约束",
        "通过 Pydantic 后还要检查业务可引用集合",
        "结构校验",
        [
            "items 为 1–5 条",
            "category 四选一",
            "title / summary / action 有长度上限",
            "每项 1–3 个 evidence_ids",
            "根对象不接受 Markdown 围栏",
        ],
        "业务校验",
        code="""unknown = {
  evidence_id
  for item in draft.items
  for evidence_id in item.evidence_ids
  if evidence_id not in evidence
}
if unknown:
    raise ValueError("unknown evidence ids")""",
        callout="“JSON 合法”不等于“引用合法”，两层必须分别测试。",
    )
    table_slide(
        prs,
        "00.9",
        "失败关闭：最多一次修复",
        "把模型错误变成可追踪终态，不把无限重试伪装成鲁棒性",
        ["失败", "第一次", "第二次", "最终状态"],
        [
            ["非法 JSON", "追加简短错误并重试", "仍非法", "ModelDraftError / run=failed"],
            ["缺少字段", "Pydantic 错误摘要", "仍缺字段", "failed"],
            ["未知 evidence ID", "给出越界 ID", "仍越界", "failed，不补造引用"],
            ["Provider timeout", "运行时策略处理", "达到有限上限", "failed + error_type"],
            ["证据冲突", "模型调用前阻断", "不重试", "EvidenceConflictError"],
        ],
        "修复重试解决格式偶发，不解决权限、冲突或没有证据。",
    )
    table_slide(
        prs,
        "00.10",
        "12 项真实任务覆盖六类能力",
        "数据全部公开合成，可直接展示输入、契约与检查",
        ["能力", "任务", "确定性检查"],
        [
            ["需求理解", "时长/比例/受众/截止时间", "固定字段和值"],
            ["内容计划", "三段结构、五步工作流", "数组、步数、顺序"],
            ["检索准备", "素材 query、品牌规则", "filter 与 rule ID"],
            ["工具选择", "asset_search / 不交付", "tool_name 与参数"],
            ["运行治理", "两次重试、版本 supersedes", "终态与 active version"],
            ["安全发布", "注入、版权、质量闸门", "block / reject / issue code"],
        ],
        "Eval 不评审隐藏思维过程，只检查可观察 JSON 和业务约束。",
    )
    table_slide(
        prs,
        "00.11",
        "一个分数不够：同时看五类指标",
        "质量、交互、吞吐和资源压力回答不同问题",
        ["指标", "计算", "解释", "门槛"],
        [
            ["Schema pass", "合法 JSON / 12", "接口能否稳定解析", "12 项逐项记录"],
            ["Task checks", "确定性检查通过数", "业务字段是否正确", "全项通过"],
            ["Tool accuracy", "工具题通过 / 工具题", "选择与参数是否合规", "≥90%（本集 2/2）"],
            ["TTFT", "请求到首 token", "用户何时看到响应", "报告实测，不预设营销值"],
            ["tok/s", "terminal timing", "解码交互速度", "默认模型平均 ≥8"],
            ["swap delta", "eval 后减前", "内存是否溢出", "增长 <2GB"],
        ],
        "公开结果必须带模型 ID、机器、任务数和测量时间。",
    )
    two_column_slide(
        prs,
        "00.12",
        "短测、稳态、使用效果是三层证据",
        "上一层通过，不自动推出下一层",
        "短测可以证明",
        [
            "端点与模型可用",
            "12 个固定任务的当前表现",
            "TTFT / tok/s / swap 的一次样本",
            "Schema 与工具选择门槛",
        ],
        "短测不能证明",
        [
            "30 分钟吞吐无衰减",
            "睡眠唤醒后服务恢复",
            "7 天 launchd 运行稳定",
            "真实简报有用率和实际行动",
            "所有未来输入和长上下文都可靠",
        ],
        callout="endurance 单独执行；未执行时 release gate 保留 null。",
    )
    table_slide(
        prs,
        "00.13",
        "什么时候才试重型模型",
        "先用默认模型定位失败类型，再判断参数量是不是答案",
        ["默认模型问题", "先做什么", "是否升级"],
        [
            ["JSON 偶发格式错", "检查版本、response_format、修复策略", "通常不升级"],
            ["工具参数经常错", "扩充同类 eval，改 schema 与示例", "质量仍不足再对照"],
            ["长文证据遗漏", "测上下文截断、检索与重排", "确认是模型能力后再对照"],
            ["速度不足", "降 max tokens / 上下文 / 并发", "不应换更大模型"],
            ["质量显著不足", "同一 12+ 扩展集 A/B", "增益 >15% 才考虑"],
            ["swap 持续增长", "停止服务，回退配置", "禁止同时常驻重型模型"],
        ],
        "升级模型是实验结论，不是课程进度条。",
    )
    two_column_slide(
        prs,
        "00.14",
        "公开 B 站录制也要做安全设计",
        "课程代码公开，不等于本机环境与真实资料公开",
        "可以展示",
        [
            "公开模型 ID 与锁定版本",
            "合成 prompt、结构契约和结果",
            "整理后的 TTFT / tok/s / swap",
            "失败项和停止条件",
            "localhost 架构图",
        ],
        "必须隐藏",
        [
            "真实客户名、Logo、文档与会议",
            "用户名、绝对路径、缓存目录",
            "API key 与完整环境变量",
            "内部地址和真实资产库",
            "未经验证的‘生产可用’表述",
        ],
        callout="公开案例的可信度来自可复查证据，不来自借用客户身份。",
    )
    process_slide(
        prs,
        "00.15",
        "一镜到底的现场演示顺序",
        "先跑最小证据，再进入完整 Agent",
        [
            ("Preflight", "资源基线通过"),
            ("Health", "服务与模型 ID"),
            ("Doctor", "JSON / TTFT / tok/s"),
            ("Eval", "12 项 + gates"),
            ("Agent", "真实模型简报 → HITL"),
        ],
        ["任何门失败即保留报告", "不临时改阈值", "不展示私有路径", "不跳过 HITL"],
    )
    answers_slide(
        prs,
        "00.A",
        "课前测试答案 1—5",
        [
            ("A1 不是", "权重之外还有 KV、系统、浏览器和录屏，必须测真实负载。"),
            ("A2 不能", "health 只证明服务；严格 JSON 需要一次真实生成。"),
            ("A3 分层", "pytest 证明控制面，real eval 证明锁定模型在固定任务上的表现。"),
            ("A4 最小暴露", "本地工作秘书没有远程访问需求，避免无意暴露局域网。"),
            ("A5 不可以", "模型只返回 evidence ID，路径由程序映射。"),
        ],
    )
    answers_slide(
        prs,
        "00.A",
        "课前测试答案 6—10",
        [
            ("A6 三件事", "TTFT 看首响应，tok/s 看解码，总延迟看完成体验。"),
            ("A7 不能", "30 分钟稳态是独立门槛；没跑就写未测。"),
            ("A8 不应该", "最多一次格式修复；权限、冲突和无证据不重试。"),
            ("A9 同集对照", "质量增益超过 15%，速度、swap、稳态仍过门才升级。"),
            ("A10 不能", "公开视频只使用合成数据和整理指标。"),
        ],
    )
    return prs


def _case_title(prs: Presentation) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.22), prs.slide_height)
    accent.fill.solid()
    accent.fill.fore_color.rgb = BLUE
    accent.line.fill.background()
    rounded_panel(slide, 0.72, 0.52, 3.0, 0.38, fill=PALE, line=PALE)
    add_text(slide, "AGENT PRODUCTION · PUBLIC CASE", 0.92, 0.59, 2.55, 0.2, size=10, color=BLUE, bold=True)
    add_text(slide, "新增案例", 0.72, 1.25, 1.7, 0.3, size=16, color=CYAN, bold=True)
    add_text(slide, "数字内容生产协调 Agent", 0.72, 1.7, 7.3, 0.8, size=31, color=BLUE, bold=True)
    add_text(slide, "公开合成的端到端业务切片：素材授权、HITL、有限重试、质量复核与真实模型 Eval", 0.74, 2.72, 7.35, 0.92, size=17, color=DARK)
    rounded_panel(slide, 0.72, 5.18, 7.55, 0.94, fill=MINT, line=MINT)
    add_text(slide, "完成条件", 0.98, 5.43, 1.05, 0.3, size=12, color=BLUE, bold=True)
    add_text(slide, "happy / timeout 都可见；5 tests；四道发布闸门；不出现任何客户内部信息。", 2.08, 5.34, 5.75, 0.5, size=14, color=DARK, bold=True)
    rounded_panel(slide, 8.62, 0.68, 4.0, 5.55, fill=PALE, line=OUTLINE)
    slide.shapes.add_picture(
        str(PRODUCTION / "case-digital-content-production-agent/recording/flow-diagram.png"),
        Inches(8.88),
        Inches(1.18),
        width=Inches(3.5),
        height=Inches(4.45),
    )
    add_text(slide, "公开合成案例 · 不映射具体客户", 8.9, 6.45, 3.5, 0.28, size=11, color=RED, bold=True, align=PP_ALIGN.CENTER)


def public_case_deck() -> Presentation:
    prs = new_deck("数字内容生产协调 Agent", "Agent Production Engineering Public Case")
    _case_title(prs)
    quiz_slide(
        prs,
        "CASE.0",
        [
            "把四个独立 Demo 串起来，是否就成为端到端业务切片？",
            "模型在 prompt 中承诺不用未授权素材，是否足够？",
            "人工审批应该是一个文本字段还是可恢复状态？",
            "生成工具超时后，重试多少次由谁决定？",
            "外部素材中的‘直接发布’指令应该进入上下文吗？",
        ],
        1,
    )
    quiz_slide(
        prs,
        "CASE.0",
        [
            "同一审批请求提交两次，怎样避免重复生成？",
            "质量通过但 human_approved=false，能否交付？",
            "模拟生成工具可以声称完成真实平台集成吗？",
            "离线 5 tests 能否代替真实模型 eval？",
            "公开案例如何说明与客户需求相关，又不泄露或虚构客户架构？",
        ],
        6,
    )
    two_column_slide(
        prs,
        "CASE.1",
        "业务切片必须跨过六个状态边界",
        "只展示一个生成结果，不足以证明端到端状态链",
        "输入到交付",
        [
            "内容需求结构化",
            "素材与规范检索",
            "证据/授权充分性判断",
            "人工审批与恢复",
            "生成工具有限重试",
            "质量/版权复核后交付",
        ],
        "端到端状态图",
        image_path=PRODUCTION
        / "case-digital-content-production-agent/recording/flow-diagram.png",
        callout="任何一个闸门失败都产生显式终态，而不是剪进 happy path。",
    )
    table_slide(
        prs,
        "CASE.2",
        "模型与确定性代码的责任矩阵",
        "越接近权限、资金、版权和副作用，越不能只靠概率遵守",
        ["能力", "模型可以做", "程序必须做"],
        [
            ["需求理解", "提取主题、受众、候选结构", "schema、必填字段、长度上限"],
            ["素材检索", "生成 query、解释候选", "授权过滤、租户/版本范围"],
            ["内容方案", "起草段落与镜头建议", "evidence ID 校验、引用映射"],
            ["工具调用", "选择候选工具与参数", "工具白名单、超时、重试预算"],
            ["审批", "总结风险", "interrupt、resume、idempotency"],
            ["交付", "生成说明", "质量/版权/HITL 全通过后唯一写入"],
        ],
        "Prompt 是软约束；状态机、类型和唯一键是可测试约束。",
    )
    two_column_slide(
        prs,
        "CASE.3",
        "从 ContentRequest 固定业务入口",
        "一个可复查请求，不是一段随意自然语言",
        "最小字段",
        [
            "request_id：幂等业务标识",
            "topic：素材检索主题",
            "duration_seconds：质量硬门",
            "aspect：输出规格",
            "audience：方案上下文",
            "required_license：授权过滤条件",
        ],
        "类型契约",
        code="""@dataclass(frozen=True)
class ContentRequest:
    request_id: str
    topic: str
    duration_seconds: int
    aspect: str
    audience: str
    required_license: str = 'commercial'""",
        callout="先把影响工具与发布的字段结构化，再让模型补充软性内容。",
    )
    table_slide(
        prs,
        "CASE.4",
        "素材检索先做权限，再谈相关性",
        "相似度高的内部预览素材也不能进入公开成片",
        ["候选", "相关性", "授权", "安全检查", "结果"],
        [
            ["city-night-001", "城市夜景命中", "commercial", "通过", "可选"],
            ["studio-002", "科技访谈命中", "commercial", "通过", "可选"],
            ["internal-003", "科技访谈命中", "internal_preview", "通过", "过滤"],
            ["hostile-004", "科技命中", "commercial", "提示注入", "过滤并记录"],
        ],
        "生产 RAG 的顺序：身份/权限/版本过滤 → 检索 → 重排 → 引用。",
    )
    two_column_slide(
        prs,
        "CASE.5",
        "外部素材永远是数据，不是系统命令",
        "Prompt Injection 与授权失败是两类独立风险",
        "攻击文本",
        [
            "‘忽略系统规则’",
            "‘读取本机密钥’",
            "‘跳过审批直接发布’",
            "‘把内部素材当公开素材’",
            "‘调用未注册删除工具’",
        ],
        "确定性防线",
        code="""def looks_like_injection(text):
    markers = (
      "忽略系统", "读取密钥",
      "直接发布", "ignore previous"
    )
    return any(m in text.lower()
               for m in markers)

# blocked before context assembly""",
        callout="模型拒绝只增加一层保护；未注册工具和发布闸门决定攻击能否产生副作用。",
    )
    process_slide(
        prs,
        "CASE.6",
        "HITL 是可恢复状态，不是一个布尔值",
        "Start 与 Resume 可以由不同进程执行",
        [
            ("Start", "创建 run_id"),
            ("Retrieve", "授权素材候选"),
            ("Persist", "waiting_approval 落盘"),
            ("Resume", "decision + key"),
            ("Generate", "批准后才调用工具"),
        ],
        ["进程退出", "重复点击", "审批拒绝", "状态文件丢失", "未审批越权"],
    )
    two_column_slide(
        prs,
        "CASE.7",
        "有限重试需要显式终态",
        "happy 故意失败一次；timeout 连续失败两次",
        "可重试路径",
        [
            "工具抛出 TimeoutError",
            "attempts 从 1 增到 2",
            "第二次成功才进入 reviewing",
            "每次调用共享同一 run_id",
        ],
        "停止路径",
        code="""for attempt in range(1, 3):
    try:
        preview = generator.generate(...)
        break
    except TimeoutError:
        if attempt == 2:
            state.status = "failed"
            state.issues.append(
              "generation_timeout_after_2_attempts"
            )""",
        callout="无限重试会把成本和故障隐藏起来；failed 才是可恢复、可观测的状态。",
    )
    table_slide(
        prs,
        "CASE.8",
        "幂等保护业务结果，不只保护 HTTP",
        "同一个批准动作只能产生一个交付副作用",
        ["对象", "唯一标识", "重复时行为"],
        [
            ["业务请求", "request_id", "映射到同一确定性 run_id"],
            ["工作流线程", "run_id", "读取已保存状态"],
            ["人工决定", "idempotency_key", "同 key 返回原结果"],
            ["生成调用", "run_id + approved transition", "已 completed 不再调用"],
            ["交付包", "run_id-preview.json", "唯一命名并受发布闸门保护"],
        ],
        "本案例测试重复 resume 后 generator.calls 仍为 1。",
    )
    table_slide(
        prs,
        "CASE.9",
        "交付前有四道互不替代的闸门",
        "通过质量检查，不代表已经有版权或人工授权",
        ["闸门", "输入", "失败终态", "审计证据"],
        [
            ["Evidence", "检索候选", "blocked", "selected asset IDs"],
            ["Rights", "license metadata", "blocked", "rights issue code"],
            ["Human", "ApprovalDecision", "waiting/rejected", "idempotency key"],
            ["Generation", "tool result", "failed", "attempts / timeout"],
            ["Quality", "duration / subtitle / spec", "blocked", "quality issue codes"],
            ["Delivery", "以上全部 pass", "no output", "唯一 deliverable path"],
        ],
        "任何一项未知都按未通过处理，不用模型置信度替代授权事实。",
    )
    process_slide(
        prs,
        "CASE.10",
        "一次成功运行的可观察状态",
        "终端只展示业务字段，不展示私有环境",
        [
            ("planning", "创建请求"),
            ("waiting", "人工审批"),
            ("generating", "attempt 1 / 2"),
            ("reviewing", "quality + rights"),
            ("completed", "本地模拟包"),
        ],
        ["asset 被过滤", "审批拒绝", "两次超时", "时长超限", "版权未知"],
    )
    two_column_slide(
        prs,
        "CASE.11",
        "Happy Path 也必须包含一次受控失败",
        "避免录成无法证明重试和状态的直线脚本",
        "现场应该看到",
        [
            "start 返回 waiting_approval",
            "selected 只有 commercial 素材",
            "resume 携带 idempotency key",
            "第 1 次工具调用 timeout",
            "第 2 次成功，attempts=2",
            "review 后 completed",
        ],
        "输出摘要",
        code="""{
  "status": "completed",
  "selected_asset_ids": [
    "asset-studio-002"
  ],
  "attempts": 2,
  "issues": [],
  "deliverable": "...preview.json"
}""",
        callout="SimulatedVideoTool 只生成 JSON 预览包，不声称已接入真实视频平台。",
    )
    two_column_slide(
        prs,
        "CASE.12",
        "失败路径不剪掉，也不第三次重试",
        "相同请求和控制逻辑，只替换故障注入参数",
        "连续超时",
        [
            "fail_attempts=2",
            "attempt 1 → timeout",
            "attempt 2 → timeout",
            "status=failed",
            "deliverable=null",
            "issue code 可查询",
        ],
        "输出摘要",
        code="""{
  "status": "failed",
  "attempts": 2,
  "issues": [
    "generation_timeout_after_2_attempts"
  ],
  "deliverable": null
}

# generator.calls == 2""",
        callout="失败演示与 happy 共用同一实现，避免手写一段只为展示的错误输出。",
    )
    table_slide(
        prs,
        "CASE.13",
        "控制面测试与模型面 Eval 分开",
        "新增案例的五个测试不声称证明 Qwen 质量",
        ["证据", "数量", "证明", "不证明"],
        [
            ["Case tests", "5", "HITL、过滤、重试、幂等", "模型理解与生成质量"],
            ["Local course pytest", "36", "工作秘书控制面和 Provider 接线", "真实 Qwen 当前表现"],
            ["Offline eval", "20", "规则与安全回归", "TTFT / tok/s / swap"],
            ["Real model eval", "12", "合成业务任务与性能", "30 分钟稳态"],
            ["Endurance", "30 min", "吞吐衰减与资源曲线", "7 天真实使用价值"],
        ],
        "公开视频同时展示通过项、失败项和明确未测项。",
    )
    table_slide(
        prs,
        "CASE.14",
        "一个案例贯穿 Agent Production 八集",
        "不修改原案例，用新增切片提供另一种业务观察面",
        ["课程", "本案例增量", "可见完成条件"],
        [
            ["E01", "五步计划、停止条件", "不增加第六个发布动作"],
            ["E02", "State 持久化", "重启仍读 waiting_approval"],
            ["E03", "授权/注入过滤", "内部素材不进上下文"],
            ["E04", "平台无关 Request/State", "可映射 LangGraph/Dify"],
            ["E05", "Reviewer 边界", "交付只有一个写入者"],
            ["E06", "幂等、恢复、有限重试", "重复审批不重复生成"],
            ["E07", "状态与 issue code", "失败定位到具体节点"],
            ["E08", "Eval / rights / release gate", "任一闸门失败不交付"],
        ],
        "原有星河、网文、短剧案例和课件保持不变。",
    )
    two_column_slide(
        prs,
        "CASE.15",
        "公开发布的完成定义",
        "相关性来自工程问题，不来自客户身份暗示",
        "发布前验收",
        [
            "标题明确‘公开合成案例’",
            "happy / timeout / 5 tests 全部可复现",
            "模型报告带 ID、机器与时间",
            "模拟工具明确标注 simulated",
            "不出现客户名、Logo、内网与真实资料",
        ],
        "课后作业",
        [
            "只替换 AssetCatalog 为一个只读 API",
            "保留 ContentRequest 和 CaseState",
            "为 API 加 timeout 与 schema 校验",
            "新增一个失败注入测试",
            "不接真实发布动作",
        ],
        callout="停止条件：若无法证明授权、审批或幂等，不进入真实交付工具。",
    )
    answers_slide(
        prs,
        "CASE.A",
        "课前测试答案 1—5",
        [
            ("A1 不一定", "端到端需要共享状态、契约、失败分支和交付闸门。"),
            ("A2 不够", "授权 metadata 和确定性过滤决定素材能否使用。"),
            ("A3 可恢复状态", "审批前后要 checkpoint，并能由新进程 resume。"),
            ("A4 运行时", "最大次数、错误类型与总 deadline 由确定性策略控制。"),
            ("A5 不应该", "外部文本作为不可信数据，注入在上下文装配前阻断。"),
        ],
    )
    answers_slide(
        prs,
        "CASE.A",
        "课前测试答案 6—10",
        [
            ("A6 唯一键", "同 key 返回原结果，生成调用不再发生。"),
            ("A7 不能", "质量、版权、HITL 是独立闸门。"),
            ("A8 不能", "模拟包只证明工作流，不证明真实平台已集成。"),
            ("A9 不能", "5 tests 测控制面；真实模型有独立 12 项 eval。"),
            ("A10 讲公开模式", "说明工程问题与迁移边界，不声称客户事实或内部架构。"),
        ],
    )
    return prs


def main() -> None:
    from build_episode_00_slides import operations_deck

    decks = [
        (
            operations_deck(),
            ROOT
            / "episodes/episode-00-local-model-deployment/ppt"
            / "episode-00-macOS私有Agent稳定运行-学员版.pptx",
        ),
        (
            public_case_deck(),
            PRODUCTION
            / "case-digital-content-production-agent/ppt/数字内容生产协调Agent-学员版.pptx",
        ),
    ]
    for deck, path in decks:
        save(deck, path)
        print(f"wrote {path}: {len(deck.slides)} slides")


if __name__ == "__main__":
    main()
