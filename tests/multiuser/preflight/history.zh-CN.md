# T02.2 历史归属与地址回收

[English](history.md) · [准备检查](README.zh-CN.md) · [T02.1 身份](identity.zh-CN.md) · [U1 场景](../README.zh-CN.md)

**改绑只影响未来投递。** 先找同一个地址 `a@orchard.test` 的两封邮件。`SIM-Copy-A-01` 在改绑前送达，两种策略下重启后都归 A。`SIM-Copy-B-02` 在改绑后送达，两种策略下都归 B。B 的原址 `b@orchard.test` 始终保持阻断，A 的新址是 `a2@orchard.test`。

## 复现与判读

从仓库根目录执行。第一条使用 Python 3.9+ 标准库和 SQLite。第二条需要仓库的 Go 工具链和竞态检测支持。两者均使用临时目录，退出后会清理。

```sh
python3 -B tests/multiuser/preflight/history.py
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardHistory$' ./internal/api
```

[回放](history.py)固定读取 [SIM-01](mock.json)，复用 T02.1 的两条验证路由。每种策略独立建库，接收同样的七封邮件。清单或任一检查不符时退出 1，传参退出 2，失败时均不输出部分报告。成功时在 `policies` 下查看每组的 `stages`。每格依次为 **A 可见 / B 可见 / 待认领 / 隔离**。`retained` 是后两项之和。

| 阶段 | `explicit-history` | `verified-email` |
|---|---|---|
| `before_login` 首登前各投一封 | 0 / 0 / 2 / 0 | 0 / 0 / 2 / 0 |
| `unverified` A 仅建立空箱 | 0 / 0 / 2 / 0 | 0 / 0 / 2 / 0 |
| `verified` A、B 分别通过验证 | 0 / 0 / 0 / 2 | 1 / 1 / 0 / 0 |
| `new_mail_restart` 各投一封并重开存储 | 1 / 1 / 0 / 2 | 2 / 2 / 0 / 0 |
| `blocked` 阻断两旧址，向 A 新址预投 | 1 / 1 / 1 / 2 | 2 / 2 / 1 / 0 |
| `rotated` A 验新址，B 验 A 原址仍冲突 | 1 / 1 / 0 / 3 | 3 / 2 / 0 / 0 |
| `reassigned` 离线改绑，尚未投新信 | 1 / 1 / 0 / 3 | 3 / 2 / 0 / 0 |
| `reassigned_restart` 各投一封并重开存储 | 2 / 2 / 0 / 3 | 4 / 3 / 0 / 0 |

原清单选择 `explicit-history`。`SIM-Past-A`、`SIM-Past-B` 和 `SIM-Past-A2` 都保留在个人箱外。`verified-email` 仅用于对照。[历史模型](history_mock.py)要求每个虚构证明匹配主体、地址和证明编号，并覆盖首封待认领邮件到验证时刻的完整区间。`received` 和 `continuity` 使用模拟时序。A 已有个人箱，前后两次走归并。B 首次已验证，直接认领自己的待认领箱。证明只覆盖对应时段，B 后来取得 A 原址不会继承 A 的历史。

## 核对改绑证据

1. 在 `backups` 查看两次停写备份。每次关闭邮件库和路由库后成对复制、逐字节比对，再重开副本。`state_sha256` 是含策略、收件时序、邮件摘要、归属、路由和审计的逻辑状态摘要。模拟确认值只在对应检查点有效。
2. [路由模型](recycle_mock.py)先把两条旧路由从修订号 2 阻断到 3。两旧址拒收，原持有人再次绑定均得到 `conflict`。换址后，原联系人分别变成他人或消失，旧证明不能沿用。B 重新验证也不能解除阻断。
3. 第二次停写后，只有 A 原址从 3 改绑到 4。检查 `audit` 的两次 `block` 和一次 `reassign`，核对路由 ID、主体、修订号和备份引用。旧收件快照失效。比较 `rotated` 和 `reassigned` 的 `owners`，每个 ID 的归属必须一致。最后检查 `messages` 的收件地址、归属和正文 SHA-256。
4. [Go 对照](../../../internal/api/orchard_history_test.go)独立使用 OwlMail 邮件目录、控制库和离线路由操作，在八个阶段对照存储与个人视图。最后按两人、七封信、两种策略检查 28 个进程内 API 响应。持有人读取返回 200，其他情况返回 404。

历史连续性和备份摘要绑定是本次模拟的前提与检查。Go 使用受信任的验证标记和自身的路由计划确认机制。模拟值不能用于运维命令。真实目录刷新、浏览器会话失效、SMTP、备份和人工复核仍需按 [U1](../README.zh-CN.md) 与[离线路由手册](../../../docs/zh-CN/Recipient-Route-Operations.md)验收。当前邮箱验证无法单独证明历史连续性。无法证明时保留 `explicit-history`，不可据此批准部署。
