# T16.3 · 不确定投递的独立对账

[English](fault_review.md) · [联合预演](README.zh-CN.md) · [原始故障模型](../preflight/faults_mock.py) · [通知调度](../preflight/delivery.zh-CN.md)

从仓库根目录运行。第一条命令执行固定的 SIM-Orchard / SIM-01 离线预演，第二条单独运行[复核测试](test_fault_review.py)。两条命令都无需账号、服务或外部网络。

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_fault_review.py
```

在 `offline.T16.3.review` 查看对账结果。按联合预演说明启用固定本机程序后，另看 `loopback.T16.3.review`。`model_sha256` 关联原始 T16.3 模型，`evidence_sha256` 关联本轮 13 项收件证据。两者均用排序键的 JSON 计算，供复算使用，不具备签认效力。

## 主矩阵与独立对照

`main` 只统计 F01–F12。14 次尝试共得到 7 份副本。按原始账本的 12 笔投递统计，5 笔已接收、3 笔失败、1 笔已取消、3 笔结果未知。`main.alerts` 按场景保留告警的顺序和重复次数。`main.differences` 中的未解释丢失、重复副本、意外外发、异常重发和未对账项均须为零。

[复核程序](fault_review.py)逐项核对投递编号、尝试数、副本数、副本编号列表、收件证据、正文字节摘要和 ICS 字节摘要。未落盘时两项内容摘要均为空。副本串单、内容不符、证据缺项或原模型变化都会使整轮失败。

以下四种情形的账本状态均保持 `unknown`，原投递只尝试一次。对账决议单独记录，不触发自动补发。

| 场景 | 收件证据 | 副本 | 模拟处置 |
|---|---|---:|---|
| F06 提交后执行者中断 | 已存储 | 1 | 确认收到，不再发送 |
| F07 最终应答丢失 | 已存储 | 1 | 确认收到，不再发送 |
| F08 最终应答丢失 | 有明确的未接收记录 | 0 | 确认未收。确需补发须单独审批，并用关联原投递的新编号 |
| F13 独立阻断对照 | 没有足够证据 | 0 | 保持隔离，阻断该次决议 |

`main.dispositions` 仅包含 F06、F07、F08。F13 单列在 `control`，要求 `isolated=true`、`blocked=true`。零副本本身不能证明未接收。`SIM-Operations` 和 `SIM-Business` 均为模拟角色。`human_confirmed=false`、`resend_approved=false`，未取得任何真实审批。公开门禁保持 `keep_closed`。
