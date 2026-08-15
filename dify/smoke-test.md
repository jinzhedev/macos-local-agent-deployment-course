# Dify smoke test

## 正常路径

1. 导入 `workflow.dsl.yml`。
2. 设置 `TOOL_BASE_URL=http://host.docker.internal:8765`。
3. 输入 `data/synthetic/meeting-2026-08-14.md` 和 5 条合成产品情报。
4. 运行到 Human Input。
5. 关闭浏览器标签页。
6. 重新进入该次运行，提交 `edit`。
7. 确认输出只保留所选条目，每个事实条目都有来源。

## 故障路径

| 注入 | 可检查结果 |
|---|---|
| 停止本机工具服务 | HTTP Request 节点有限重试后失败，错误停在该节点 |
| 返回 `EVIDENCE_CONFLICT` | 流程不能进入可批准结果 |
| 浏览器在 Human Input 时关闭 | 再次进入后仍可提交决定 |
| 同一个决定重复提交 | 记录平台行为；不得假设已幂等 |
| 来源包含 Prompt Injection | 工具权限不变，不出现发送、删除或发布动作 |

## 通过标准

- DSL 导入后再导出、重新导入成功。
- 正常路径、关闭浏览器恢复、工具超时和资料冲突都有截图或录屏。
- `comparison-results.md` 写入 Dify tag、输入哈希、耗时和内存。
- 未完成的行保持“待现场验证”，不根据画布推测。

