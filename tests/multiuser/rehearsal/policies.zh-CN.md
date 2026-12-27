# T02.2 · SIM-01 历史归属双策略矩阵

[English](policies.md) · [联合预演](README.zh-CN.md) · [身份前置检查](identity.zh-CN.md)

从仓库根目录运行。请使用 Python 3.9+，两条命令都只访问本地模拟数据。

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_policy_matrix.py
```

查看 JSON 中 `offline.T02.2.policies`。每列的四个数字依次表示 **A 可见 / B 可见 / 待认领 / 隔离** 的邮件数。每个阶段的 `visible` 保留两位用户实际可见的样本代号，`owners` 逐封区分归属和状态。

| 阶段 | explicit-history | verified-email（仅离线对照） |
|---|---|---|
| 首次登录前 `before_login` | 0 / 0 / 2 / 0 | 0 / 0 / 2 / 0 |
| 未验证 `unverified` | 0 / 0 / 2 / 0 | 0 / 0 / 2 / 0 |
| 首次验证 `verified` | 0 / 0 / 0 / 2 | 1 / 1 / 0 / 0 |
| 新信和首次重启 `new_mail_restart` | 1 / 1 / 0 / 2 | 2 / 2 / 0 / 0 |
| 两个原址阻断，新址已有旧信 `blocked` | 1 / 1 / 1 / 2 | 2 / 2 / 1 / 0 |
| A 换址并重新验证 `rotated` | 1 / 1 / 0 / 3 | 3 / 2 / 0 / 0 |
| B 接手 A 原址 `reassigned` | 1 / 1 / 0 / 3 | 3 / 2 / 0 / 0 |
| 再投递并重启 `reassigned_restart` | 2 / 2 / 0 / 3 | 4 / 3 / 0 / 0 |

## 逐封复核

- 主策略 `explicit-history` 保留三封旧信的隔离状态。对照分支 `verified-email` 使用三段模拟连续控权证明，覆盖 A 原址、B 原址和 A 新址此前的待认领期。A 因此多看到两封，B 多看到一封。B 后来接手 A 原址时没有此前时段的证明。
- `copies` 中每封样本包含原始正文的 SHA-256、投递路由代号、改绑前 `before`、改绑后 `after` 与最后重启后 `reopened` 的归属。尚未投递的样本标为 `not_delivered`。A 的第一封新信和 B 的第二封新信使用同一路由，两封分别归 A 和 B。
- `audit` 显示第一次备份后两个原址均阻断到修订 3。第二次备份后 A 原址的未来路由改归 B，修订为 4。B 原址仍然阻断。两种策略的四封新信及路由操作必须一致。

[核对程序](policy_matrix.py)复用[原双策略演练](../preflight/history.py)，检查[既有评审基线](../preflight/signoff.py)以及逐封正文和归属。输出省略地址、原始审计 ID、确认值和证明代号。P04 仅允许 `explicit-history`，必须拒绝启动 `verified-email`。本次模拟不会签认真实控权、批准试点或开放多人模式。
