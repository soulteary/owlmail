# T02.0–T02.1 · 身份准备与邮箱声明模拟

[准备清单](README.zh-CN.md) · [English](identity.md) · [身份契约](../../../docs/en/Stargate-Identity-Contract.md) · [部署约束](../../../docs/zh-CN/Stargate-Deployment.md)

**待目标环境确认。** 身份管理员负责登记，A、B 分别确认各自的验证渠道，平台与邮件运维复核路径。T02.0 判断能否安排联调，T02.1 在此只做[离线模拟](#t021-离线模拟)。[公开启动门禁](../../../internal/config/mode.go)保持关闭。

## 已核实的实验基线

- [U0 版本表](../../../examples/multiuser/u0/versions.json)中的 Stargate 为 v1.8.5（`245bce12ba70`）。[上游 Compose](https://github.com/soulteary/stargate/blob/245bce12ba7044cd646e5d6d853bf74ff7ff967e/examples/full-stack/compose.yml)的 Warden 1.9.3、Herald 1.9.2 镜像引用与版本表一致，代理为 Traefik v3.7.12。这里只比对源码和配置。
- [U0 配置](../../../examples/multiuser/u0/compose.yaml)要求显式 ID。[生成器](../../../examples/multiuser/u0/prepare.py)设置代理白名单并创建两个合成身份。[U1 浏览器](../browser.cjs)用独立会话读取同一 Mailpit 邮件池。两人独立控权仍缺证据。
- [U1 七封邮件矩阵](../README.zh-CN.md)覆盖双策略、换址和重分配。[候选复测](../Candidate-CLI.zh-CN.md)还完成进程重启。[省略声明的对照](../u1.py)只验证下游行为。目标部署的声明来源、过期与网络边界仍需实测。

## T02.0 · 复核 SIM-01 身份盘点

在仓库根目录执行 `python3 -B tests/multiuser/preflight/inventory_mock.py`。[离线盘点](inventory_mock.py)固定读取模拟清单，核对 U0 至 U2 的六份实验输入，并把[参与者记录](signoff.zh-CN.md)与[业务投递路由](delivery.zh-CN.md)逐项匹配。命令不接收参数，不读取部署记录，不连接服务。实验输入变化后须重新复核。

查看 `tasks["T02.0"]` 中每位参与者的验信渠道和路由。两个独立的虚构验信渠道属于模拟假设，原 U1 实验共用 Mailpit。输出使用路由代号，省略邮箱地址。

| 路由 | 原用途 | 重分配后 |
|---|---|---|
| `SIM-Route-A` | A 原址 | 仅未来投递归 B，修订号 4 |
| `SIM-Route-A2` | A 新址 | 未来投递归 A，修订号 2 |
| `SIM-Route-B` | B 原址 | 保持阻断，修订号 3，无未来收件人 |

`explicit-history` 下 A、B 各保有两封，另三封历史信保持隔离。对照策略不产生目标权限。`target.status` 保持 `not_signed`，`approved_policies` 与 `human_signatures` 均为空。目标环境仍需下表所列独立控权证据。

## 目标环境登记

按环境和批次关联受限记录。公开清单只填角色代号、版本、结论和证据编号。实际身份、地址、原始请求头、验证码、凭据和邮件留在受限环境。

| 责任方 | 准备完成的判据 |
|---|---|
| 身份管理员 | 登记目录、Warden、Herald、Stargate、代理的实际版本和配置修订。确认每个身份源使用固定 namespace，Warden 设置 `REQUIRE_EXPLICIT_USER_ID=true` 并返回 `user_id`。生命周期记录能证明换邮箱或电话时 ID 不变，注销后不复用。 |
| A、B 与邮件运维 | 两人各自确认独占、已可收信的验证邮箱。登记 A 原址、A 新址、B 原址及回收安排。逐一核对下方两条路径，别名需有权威映射。[地址规范化](../../../internal/mailbox/address.go)保留本地部分大小写和 `+tag`，仅规范化域名。 |
| 身份与平台运维 | 给出声明来源、有效期和刷新规则。[代理配置](../../../internal/identity/proxy.go)只信任实际私有连接来源，后端不公开。代理先剥离外来身份头，仅从成功的 ForwardAuth 响应回填 `X-Auth-User`、`X-Auth-Email`、`X-Auth-Email-Verified`。认证失败或超时停止转发。 |
| OwlMail 运维与独立复核人 | 明确策略适用域、待认领期限、历史归属证据、回收责任人和停写备份窗口。复核[离线路由流程](../../../docs/zh-CN/Recipient-Route-Operations.md)，先阻断旧路由，核实新持有人，再按新修订号单独改绑未来投递。历史不随地址转移。 |

**验证信**　Warden 显式身份 → Stargate → Herald 邮件验证 → A 或 B 已能访问的专属邮箱。不得依赖尚待认领的 OwlMail 邮箱接收登录验证码。

**业务信**　Phorge 通知地址 → Gorge → TLS SMTP 信封收件人 → OwlMail 路由。核对登录声明地址和最终收件人一致。投递系统账号只负责发信。

### 受限归属登记表

复制到受限记录中填写。前两列为 U1 演练计划，后两列由参与者与身份管理员确认。空栏表示待确认。

| 地址代号 | 计划变更 | 回收时核实的归属或阻断状态 | 控权证据编号与覆盖时段 |
|---|---|---|---|
| A 原址 | A → 阻断 → B 仅收新信 | | |
| A 新址 | A 验证后绑定 | | |
| B 原址 | B → 保持阻断 | | |

### SIM-Orchard · SIM-01 模拟场景

**以下为虚构的 mock 输入和预期，未做实测，不计入验收证据。** 沿用上文 U0 身份版本，在 `SIM-Domain`（`orchard.test`）使用 `explicit-history`。假设七封业务信均在保留期内，计数按 A / B 顺序，验证信单独处理。

| 步骤 | 模拟输入 | 预期结果 |
|---|---|---|
| 1 · 身份 | `SIM-Directory` 仅使用 `SIM-Team` 命名空间。两名独立参与者分别使用 `SIM-A`、`SIM-B`。 | 两个主体互异，换址后各自 ID 不变。 |
| 2 · 两条路径 | 上游将发往 `a@orchard.test`、`b@orchard.test` 的 Herald 挑战分别送至专属的 `SIM-BoxA`、`SIM-BoxB`。 | 验证信仅各自可见。`SIM-Routes` 保持业务地址不变，登录声明、Phorge 通知地址和 SMTP 信封收件人逐字相同。 |
| 3 · 首登 | 两个原址各预投一封。A 先以未验证邮箱访问，再完成验证。B 首次访问时已验证。 | A 起初为 `verification_required`。验证后两者均为 `bound`，可见 0 / 0，旧信两封隔离。 |
| 4 · 新信 | 各投一封新信并重启。 | 可见 1 / 1。两封新信只归各自的个人箱。 |
| 5 · 阻断 | 暂停相关投递，停写备份，离线阻断两个原址。向 A 新址 `a2@orchard.test` 预投一封。 | 原址拒投。新址邮件待认领，可见数仍为 1 / 1。 |
| 6 · 换址 | 更新目录并作废旧验证。将新址挑战送至 `SIM-BoxA`，将 A 原址挑战改送 `SIM-BoxB`，两人重新验证。 | A 新址已绑定。B 在 A 原址上仍为 `conflict`。可见 1 / 1，隔离三封。 |
| 7 · 改绑 | 核实 B 控权，再次停写备份，按最新修订号将 A 原址的未来投递改给 B。向两个当前地址各投一封并重启。 | 可见 2 / 2，另三封隔离。A 旧信仍归 A，B 原址保持阻断。双方按 ID 读取对方的信均返回 404。 |
| 8 · 独立反例 | 回到步骤 2，改为两人都能读取同一个验证箱。 | 即使两个地址不同，仍无法证明独立控权。T02.0 受阻，停止后续认领和改绑。 |

## T02.1 离线模拟

在仓库根目录执行统一演练。仅使用虚构的 [SIM-01](mock.json)，不读取真实会话、不发验证码，也不连接身份服务。

```sh
python3 -B tests/multiuser/preflight/rehearse.py
```

[身份模型](identity_mock.py)按[代理契约](../../../internal/identity/proxy.go)和[个人箱状态](../../../internal/mailbox/status.go)模拟判定。[测试](test_identity_mock.py)核对下列结果。输出的 `status` 是模拟值，`visible` 只含虚构副本编号。

| 查看 `cases` | 模拟预期 |
|---|---|
| `untrusted_peer`、`auth_failed`、`missing_subject` | 401。客户端身份头被剥离，代理只复制成功响应白名单。认证超时时停止转发，模型用 503 表示不可用。 |
| `no_email`、`missing_evidence` | 分别为 `unbound` 和 `verification_required`。空箱不增加路由。主体、渠道、挑战、收件箱、本地部分大小写或加号标签不符，均不得绑定。 |
| `non_session`、`non_warden`、`wrong_version` | 固定版只采信 Warden 会话中版本为 1 的 Herald 邮件验证证据。这三项均为 `verification_required`。 |
| `verified_a`、`verified_b` | 均为 `bound`，历史为 `retained`。上表第 4 步之前的 `verified_routes` 独立保存两条未来路由，旧信两封继续隔离。 |
| `before_expiry`、`expired`、`email_changed`、`email_restored` | 以原验证时刻计，86,399 秒仍有效，86,400 秒即失效。刷新发现换址会清除证据，改回原址也不恢复。现有主体只能看到自己的 `SIM-Existing-A`。 |
| `subject_changed`、`conflict`、`control_unavailable` | 刷新发现主体变化返回 401。路由冲突不转移归属。控制库不可用返回 503，不展示个人信件。 |

已有信件和冲突是独立对照，不计入七封信。命名空间、ID 不复用和独立控权属于模拟前提，真实部署仍需查验目录生命周期、网络边界和双方确认记录。T02.1 不执行地址重分配。

## 如何判定

1. 固定版 [Stargate](https://github.com/soulteary/stargate/blob/245bce12ba7044cd646e5d6d853bf74ff7ff967e/src/internal/handlers/verified_email.go#L72-L124)核对成功的邮件挑战、主体和精确邮箱。验证证据自验证时起最多有效 [24 小时](https://github.com/soulteary/stargate/blob/245bce12ba7044cd646e5d6d853bf74ff7ff967e/src/internal/config/config.go#L18-L19)，滑动访问不续期。示例的 30 秒是目录刷新间隔。[刷新发现换址](https://github.com/soulteary/stargate/blob/245bce12ba7044cd646e5d6d853bf74ff7ff967e/src/internal/handlers/auth_refresh.go#L53-L72)会清除证据。目标参数需单独确认。
2. 共用验证箱、只有目录地址或当前控权不明时，T02.0 受阻，禁止自动认领。仅历史连续性未知时，明确选择 `explicit-history`，已验证后只绑定未来投递，隔离历史仍按保留期清理。只有能证明整个待认领窗口内归属连续的范围才可选择 [`verified-email`](../../../internal/mailbox/store.go)。
3. 缺少目标材料时维持待确认。上表证据齐备并经复核后完成 T02.0。待 T17.0 备妥隔离候选后安排 T02.1 实测。T02.2 复核历史和回收，T02.3 单独签认适用范围。勿将会清理临时卷的 U1 脚本接入现有环境。
