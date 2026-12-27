# T16.4 · 投递路径三方复核与值守

[English](delivery_roles.md) · [联合预演](README.zh-CN.md) · [不确定投递对账](fault_review.zh-CN.md) · [原撤回模型](../preflight/delivery_review.py)

从仓库根目录运行。第一条命令执行 SIM-Orchard / SIM-01 离线预演，第二条单独验证[三方记录](test_delivery_roles.py)。

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_delivery_roles.py
```

在联合结果中查看 `offline.T16.4.roles`。启用本机双程序时另看 `loopback.T16.4.roles`。每轮的三条模拟记录都引用该轮证据摘要 `evidence_sha256`、原撤回模型摘要 `reference_sha256` 与值守安排摘要 `duty_sha256`。当前范围只有 `explicit-history`，原模型中包含双策略的汇总数不能当作本轮通知数。

| 模拟角色 | 复核内容 |
|---|---|
| 业务负责人 `SIM-Business` | F06、F07 禁止重发。F08 如需补发，另行批准并使用关联原投递的新编号。本轮无补发授权。 |
| 邮件运维 `SIM-Operations` | 根据收件证据分别记录三笔未知结果的处置。核对 F05、F06、F07、F10 保持原生归属，只有新任务可走旧路径。 |
| 独立复核人 `SIM-QA` | 复算业务与运维记录摘要，确认主矩阵无未决项。独立对照 F13 证据不足，继续隔离并阻断该次决议，`control.records` 必须为空。 |

## 何时暂停与复核

`monitor` 沿用原分工。`SIM-Duty` 负责协调停止，`SIM-Messaging` 监控队列、租约与回写，暂停新任务的创建和领取。邮件运维保留账本并核对副本，业务方判断通知需求，独立复核人核对全套记录。串箱、越权收件、意外外发、无法解释的丢失、重复、意外重发、未决投递或恢复不一致均触发停止。

恢复前保留检查点与增量，核对在途任务和收件副本，清空待回写项，复验受影响的路径。按 [T02.3 的复验规则](scope.zh-CN.md)，Phorge、Gorge、路由、队列、租约、账本或重试策略变更须重验 T16 和 T17 的投递恢复与对账。经独立复核后由业务和运维重新决议，禁止自动恢复。

[复核程序](delivery_roles.py)每轮对 12 份改动后的副本逐项验证拒绝结果。缺少角色、复核人兼任、重复记录、证据不一致、值守缺项、自动恢复、擅自补发、主矩阵未决、为 F13 出具记录或声称真人确认均会失败。调用方须从当轮证据独立复算摘要，再调用 `verify`。摘要只用于比对。脚本没有签名、切换或恢复服务的能力。真人签认仍为空，公开门禁保持关闭。
