# 本地 Agent 产品情报

Local Chief of Staff 第一版处理会议音频、本地文件、RSS 和指定网址。核心数据保存在 SQLite；词法检索使用 FTS5，本地向量适配器提供第二路召回，再通过 RRF 合并。

机会：企业培训客户需要能展示 HITL 重启恢复和重复审批幂等的纵向切片。

工程限制：产品核心原生运行在 macOS。OrbStack 只承载 Dify 和可选的观测后端，避免与 MLX 模型长期争夺内存。

