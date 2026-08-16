# Dify 现场证据目录

截图来自 2026-08-16 的 Dify 1.16.1 / OrbStack 本机实测。输入只包含课程中的合成会议和合成产品情报。

这些截图属于旧 `workflow.dsl.yml` HTTP 边界实验，不是新版 `workflow.code-only.dsl.yml` 的 Code + DeepSeek 运行证据。新版尚未按本次修改重新导入或运行；完成后应另存截图，不能复用本目录文件冒充通过。

- `01-imported-canvas.png`：`workflow.dsl.yml` 导入后的 7 节点画布。Dify tag 通过 Git 和 API 单独核对，见 `comparison-results.md`。
- `02-waiting-human-input.png`：正常输入运行到 Human Input 后的表单。
- `03-resumed-after-reopen.png`：提交后重新打开同一 Human Input 表单；页面明确显示该表单已经处理，用于记录重复进入时的拒绝行为。关闭原页面后首次重新进入并继续提交的结果，见 `comparison-results.md` 中的 Run/节点实测记录。
- `04-tool-timeout.png`：本机工具服务停止后，由 Dify Console API 实时读取并裁剪的 Run/节点证据；HTTP Request 节点重试 1 次后因 503 失败。
- `05-conflict-not-blocked.png`：资料冲突的实际失败证据；两条冲突资料被当作 `ready`，流程仍进入 Human Input。
- `06-reimport-success.png`：Dify 导出的 `0.7.0` DSL 以新 App 重新导入后的完整画布。

`05-conflict-blocked.png` 没有生成，因为当前课程工具没有阻断冲突。生成一张“已阻断”的图会把未通过项写成通过。

截图没有 Token、真实会议、联系人、私有域名或未发布业务资料。实测数值和未通过项见 `comparison-results.md`。
