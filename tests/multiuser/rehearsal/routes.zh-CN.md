# T02.2 · 停写、阻断与未来路由改绑

[English](routes.md) · [联合运行](README.zh-CN.md) · [双策略模型](policies.zh-CN.md) · [路由操作说明](../../../docs/zh-CN/Recipient-Route-Operations.md)

在仓库根目录执行以下命令。第一条使用临时 SQLite 数据库和命令替身做回归。第二条需要[联合运行说明](README.zh-CN.md)中的两份固定程序。只使用新建的 SIM-01 实验目录。

```sh
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_route_audit.py
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

查看 JSON 的 `loopback.T02.2.audit`。P04 使用 `explicit-history`。每次停写都先等待上游任务结束和实验进程正常退出。每次操作前检查监听记录、锁和 SQLite 日志文件均已清理。按原安装目录完整备份并核对路径、权限和文件摘要，备份与源目录分开保留至本轮演练结束。

| 停写后的备份 | 信件数 | 操作 | 路由修订 | 原主体 → 操作后的主体 |
|---|---:|---|---|---|
| `SIM-Backup-1` | 4 | 阻断 A 原址 | 2 → 3 | A → A，停止投递 |
| `SIM-Backup-1` | 4 | 阻断 B 原址 | 2 → 3 | B → B，停止投递 |
| `SIM-Backup-2` | 5 | 将 A 原址今后的投递改给 B | 3 → 4 | A → B，恢复投递 |

阻断期间，原持有人再登录出现冲突。A 以新地址验证后绑定 A2，修订为 2。即使 B 已通过 A 原址的模拟验证，该地址也继续阻断，直到第二次停写、备份和确认改绑。之后 B 原址仍为 `blocked`。两人原有个人箱保持不变。

- `checkpoints` 记录两个操作前状态。首份备份有 0 条运维操作记录，第二份有 2 条。每次复验均检查两份备份仍与创建时一致。
- `transitions` 将检查结果、只读计划、显式离线确认、执行回执与持久化的 `binding_audit` 逐项核对。检查目标主体、源箱、目标箱、路由标识、修订、操作原因、计划摘要和操作记录标识。实际标识与确认值仅在本次实验内部使用。每次应用只允许控制库文件发生变化。
- `controls` 要求 CLI 分别拒绝直接改绑未阻断路由、遗漏离线声明、确认值来自不同计划及复用已过期的修订。拒绝时必须得到对应错误。
- `operator_records` 只统计运维操作，共 3 条。可信登录和冲突证据分别核对。重启与回退后重新读取个人箱、路由与审计，重复登录不会增加运维操作计数。

权限验证和操作人均为模拟。实验使用独立临时副本检验操作顺序和程序行为。真实控权、停写窗口、备份保管、操作人和复核人仍需目标环境证据。
