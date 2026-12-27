# T17.5 · 从独立复核交接到模拟决议

[English](decision_input.md) · [联合预演](README.zh-CN.md) · [交接代码](decision_input.py)

交接只接收既有 SIM-Orchard / SIM-01 场景。`review_batch=27` 标识 T17.4 的证据格式和历史基线。第二十八批会从本轮十个前置任务重建该记录。交接保留 `review_sha256` 和 `evidence_sha256`，不授予任何权限。

1. 将输入投影至 T17.4，跳过已经存在的 T17.5 输出，不修改原件。验证离线复核记录的固定摘要，再从同一组身份、投递和恢复记录重新运行[跨阶段核对](cross_review.py)。即使改写者重算外层摘要，重建结果不一致仍会阻断交接。
2. 离线记录没有程序和平台。回环记录还需匹配实际程序、配置和当轮检查点。两平台的增量补充材料仅允许生成文件的总字节数变化，并要求其为正整数。摘要不能证明执行时间、来源真实性或真人授权。
3. 只将两名模拟参与者的 `explicit-history` 范围、七个记录代号、模拟复核人和复验事项等必要信息交给决议流程。F13 仍单独隔离，缺少收件结论。备份后的增量有收件证据，但用户仍缺一封。两者均不允许自动重发，未授权导入或恢复服务。

`target=not_signed` 和 `public_gate=keep_closed` 始终保留。单组记录无法替代[双平台复核包](qa_packet.py)。模拟交接失败时应退回相关任务复核。

在仓库根目录运行[离线测试](test_decision_input.py)。

```sh
python3 -BO -m unittest discover -s tests/multiuser/rehearsal -p test_decision_input.py
```
