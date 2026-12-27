# T02.1 · 身份声明与个人箱归属

[运行演练](README.zh-CN.md) · [English](identity.md) · [SIM-01 身份清单](../preflight/identity.zh-CN.md)

在仓库根目录执行以下命令。第一条仅运行本项回归，第二条输出三项演练的离线结果。

```sh
python3 -OB tests/multiuser/rehearsal/test_identity.py
python3 -B tests/multiuser/rehearsal/run.py
```

## 如何核对 32 项模拟判定

查看 `offline.T02.1.cases`。[检查程序](identity.py)逐项比对[身份模型](../preflight/identity_mock.py)给出的状态码、转发标志、投递状态、历史状态和可见副本。验证渠道 `SIM-BoxA`、`SIM-BoxB` 各自独立是模拟前提。两条原址路由须与 T16.1 收件人映射一致。

| 模拟结果 | 数量 | 复核重点 |
|---|---:|---|
| `unauthorized` | 4 | 不可信连接、认证失败、缺少主体、刷新时主体改变，均为 401 |
| `unavailable` | 2 | 认证超时停止转发，控制库不可用时请求已经到达下游。模型均返回 503 |
| `unbound` | 1 | 有主体但无邮箱，只能看到空个人箱 |
| `verification_required` | 21 | 缺证据、来源或渠道不符、挑战失败、地址大小写或加号标签不符、证据来自未来或已失效等均不新增绑定 |
| `bound` | 3 | A、B 首次验证后各可见 0 封。已有证据到第 86,399 秒仍有效 |
| `conflict` | 1 | B 提交 A 原址时路由仍归 A |

[代理模型](../preflight/proxy_mock.py)检查连接来源、后端入口范围、剥离客户端身份字段及成功响应白名单。目录刷新发现换址后清除验证证据，恢复原址也须重新验证。第 86,400 秒起证据失效。离线对照使用的 `SIM-Existing-A` 不计入七封样本。

## 如何核对本机结果

按[运行说明](README.zh-CN.md)同时提供 `--candidate` 和 `--gated`，查看 `loopback.T02.1`。P04 评审程序仅从本机回环地址接收合成身份声明。

1. 已有两封待认领旧信。缺身份返回 401。A 缺验证和只提供主体时均可见 0 封。两条路由仍为 `pending`，修订号 1。
2. 在 `explicit-history` 下，A、B 各自验证后均为 `bound` 和 `retained`，均可见 0 封。B 提交 A 原址得到 `conflict`。只读查询确认两条路由仍各归原主体，修订号均为 2。
3. `after_delivery` 复用 T16.1 投给 B 的 `SIM-Copy-B-01`。用未验证声明分别模拟证据过期、临时换到 A2 和恢复 B 原址。三次均须重新验证，B 仍仅看到同一副本，A 按 ID 读取返回 404。没有新增 A2 路由。

本机检查只观察 OwlMail 收到声明后的行为。独立控权、真实代理和目录刷新、实际失效时间、认证超时与控制库故障仍需目标环境确认。报告保持 `target_tested=false`。此步不执行地址回收或签认。
