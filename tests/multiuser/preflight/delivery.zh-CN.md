# T16.0–T16.1 · 通知调度盘点与单封投递预演

[English](delivery.md) · [准备检查](README.zh-CN.md) · [固定版本](../../../examples/multiuser/u0/versions.json) · [多人发布条件](../../../docs/en/Multiuser-Release-Readiness.md)

**待环境。** 已确认实验环境使用 `legacy`。目标部署的版本、模式、消费者和投递记录尚待核实。通知平台负责人会同 Phorge、Gorge 运维完成本表。盘点阶段只查阅脱敏材料，不切换模式、不发信。

## 已有路径和可复用的部署材料

- **U2 实验。** Phorge 日历事件 → 临时 MariaDB 中的 SQL 队列 → 脚本依次运行发布和邮件 worker → PHP 适配器 `u2-only` → Gorge 同步 `/api/mailer/send` → 唯一 SMTP 后端 `owlmail-only` → OwlMail 隐式 TLS。见[配置](../phorge/configure.php#L15-L31)、[控制脚本](../phorge/control#L19-L32)、[数据库](../phorge/compose.phorge.yaml#L3-L6)和[投递配置](../../../examples/multiuser/u0/prepare.py#L89-L107)。[确认丢失对照](../Notifications.zh-CN.md)直调 Gorge，只观察到一次 DATA，未覆盖租约恢复。保留该回归。
- **原生投递。** Phorge 同一事务写邮件与 `metamta_gorgeoutbox` → worker 转入 taskqueue → `GorgeMailDeliveryWorker` 经 Conduit 准备快照 → `GorgeMailSubmitWorker` 复核收件授权及静默策略 → mailer 记录 `gorge_mail_delivery` 和 `gorge_mail_attempt`，经 SMTP 投递。worker 按递增修订号将结果写回 PHP，独立任务补回写。以 `deliveryID` 关联各段，另核实实际收件副本。见[原生协议](https://github.com/soulteary/gorge/blob/e9ca3b7af2cc8914207fc22ffb499f5069d3364c/docs/modules/mailer.md#L161-L198)。
- **模板边界。** Phorge [生产配置](https://github.com/soulteary/phorge/blob/e2eab00eb21ee9ff04b66b27ea835673f3e6027b/docker-compose.production.yml#L111-L133)先以 `legacy` 迁移，再由邮件配置任务发布 `native`。核对最终生效的生产者配置。Gorge [演示](https://github.com/soulteary/gorge/blob/e9ca3b7af2cc8914207fc22ffb499f5069d3364c/deploy/compose/demo/docker-compose.demo.yml#L210-L230)使用免认证明文 SMTP，不能沿用到多人环境。[定时触发器](https://github.com/soulteary/gorge/blob/e9ca3b7af2cc8914207fc22ffb499f5069d3364c/docs/modules/scheduler.md#L1-L15)与邮件任务消费分开记录。

## T16.0 · 对照实验与模拟盘点

在仓库根目录执行 `python3 -B tests/multiuser/preflight/inventory_mock.py`。[离线盘点](inventory_mock.py)检查已复核的实验文件，将[换址后的路由](identity.zh-CN.md)和既有模拟账本对齐。查看 `tasks["T16.0"]` 中三份范围不同的记录。

| 字段 | 含义 |
|---|---|
| `u2` | 实验使用 `legacy`，由脚本分阶段运行 SQL worker，未验证目标原生账本。 |
| `simulation` | SIM-01 模拟 `native`、同一主库及唯一 TLS 后端。`explicit-history` 下两条有效路由各收到四封业务通知，不含换址前邀请、To/Cc 对照或第二策略。 |
| `target` | 实际模式未知（`null`），尚未联调、签认或安排迁移。 |

`conditional_work` 仅供确认缺口后选用。N01 对应迁移和 outbox，N02 对应常驻消费者、租约和 Conduit，N03 对应账本、回写及唯一 TLS 目标，N04 对应告警和切换。若目标只有 `legacy`，登记 `T16.0.native_gap`，补接后更新盘点。若已部署 `native`，核实实际运行证据再安排 T16.1。实验与模拟结果均不自动安排这些工作。

## T16.1 · SIM-Orchard 单封投递预演

在仓库根目录运行 `python3 -B tests/multiuser/preflight/rehearse.py`。[模拟器](delivery_mock.py)只接受 [SIM-01](mock.json) 和身份步骤确认的两条虚构路由。按 U0 版本的 `native` 语义模拟，不启动上游服务，不建立 HTTP、SMTP 或 TLS 连接，不计入目标部署验收。

1. 在[身份场景](identity.zh-CN.md)第 4 步，`SIM-A` 邀请 `SIM-B` 参加日历活动。只跟踪发给受控域 `SIM-Domain` 下 `b@orchard.test` 的通知。
2. 假设常驻调度器驱动 `SIM-Queue`，`SIM-Worker` 按租约领取任务。邮件、outbox 和投递账本共用 `SIM-Meta` 主库。
3. 预期关联别名为 `SIM-Event-01` → `SIM-Mail-01` → `SIM-Outbox-01` → `SIM-Task-01` → `SIM-Delivery-01`（第 1 次尝试）→ `SIM-Copy-B-01`。
4. SMTP 仅经隐式 TLS 投向 `SIM-Owl`，禁止备用外发。验证信独立分流。按事件标识和 ICS 摘要核对 B 的一份副本。
5. 本例[投递账本修订号](https://github.com/soulteary/gorge/blob/e9ca3b7af2cc8914207fc22ffb499f5069d3364c/go/internal/mailer/delivery.go#L69-L149)依次为 `prepared=0`、`submitting=1`、`accepted=2`。若 PHP 回写中断，预期恢复日志对应终态 `revision=2`，`projectionPending` 从 `true` 变为 `false`，SMTP 尝试仍为一次。
6. 若只有日志而缺账本，暂停投递并核对。若实际为 `legacy`，只记同步路径结果。两种情况均不能通过原生验收。

**可核对的结果。** 临时 SQLite 用不同表模拟队列、账本和收件端。独立后台线程检查表结构、版本、恢复能力和单一目标，邮件与 outbox 在同一事务提交后才领取任务。本例合并准备与提交两个阶段为一项任务，提交前复核租约、静默策略和收件授权。接收后关闭数据库，重开补写模拟 PHP 状态，再次重开读取正文及 ICS 摘要。预期 `copies=1`、`attempts=1`、`projection_revision=2` 和 `live_delivery=false`。退出时清理临时目录。

[反例测试](test_delivery_mock.py)覆盖迁移或恢复能力缺失、发布回滚、重复领取、过期租约、静默或授权变化、错误后端和旧修订重放。CA、主机名、系统账号、实际租约接管与多服务故障仍待目标环境验证。

## 目标环境待补材料

记录环境代号、可用窗口、复核人及每项证据编号。仅保存脱敏引用，排除凭据、连接串、真实地址、邮件内容和展开后的配置。

| 负责人 | 需要核实的事实 |
|---|---|
| Phorge 运维 | 配对版本、运行制品摘要和 Gorge 源码未改动证明。生效的 `metamta.gorge-delivery-mode`、通知权限、PHP 适配器、旧任务归属与积压。 |
| 调度负责人 | taskqueue 后端、实际消费者与副本数、租约和续租、重试与恢复窗口、Conduit 及静默策略。提供 worker 就绪和实际领取记录。若使用定时触发器，另记其执行归属。 |
| 数据库与 Gorge 运维 | 迁移记录覆盖 outbox、投递、尝试和恢复。核对 PHP、`GORGE_MAILER_DELIVERY_DSN`、`GORGE_WORKER_MAIL_OUTBOX_DSN` 指向同一实例的 `metamta` 主库。核实 `/api/mailer/delivery-capabilities` 的 `schemaVersion=1` 和 `recovery=true`、只读投递查询、`projectionPending` 积压及 PHP 回写观测。 |
| 邮件运维与业务负责人 | 唯一 OwlMail 目标、允许域、CA 和主机名、隐式 TLS、只投递账号、禁止备用外发的出口策略。确认验证信独立、收件证据来源和不确定结果对账责任人。 |

## 完成判据与后续工作

T16.0 需要有证据支持的目标拓扑、差异及每项缺口的负责人。目标模式未知时继续待核。若确认只有同步投递，盘点可记录这一结论，T16 仍待验收。

若缺原生链路，按四项估工。先预演队列及邮件库迁移，再接通实际消费者和 Conduit，随后核实单一 SMTP 目标、账本及回写，最后在 T16.1 用合成事件验证全程。验收程序只创建事件、等待和采证。按目标收件人和副本核对，移除原生验收对[固定四个旧任务](../phorge/events.php#L98-L101)的依赖。

只自动重试明确未接收的暂时失败。`accepted` 且回写未完成时只补回写。`unknown` 保留原尝试，人工核对收件证据，未决阻断签认。撤回时暂停新任务，原生在途仍由原消费者排空或核对。见 [Phorge 切换与回退](https://github.com/soulteary/phorge/blob/e2eab00eb21ee9ff04b66b27ea835673f3e6027b/DOCKER.md#L568-L619)和 [Gorge 只读对账](https://github.com/soulteary/gorge/blob/e9ca3b7af2cc8914207fc22ffb499f5069d3364c/docs/modules/mailer.md#L250-L276)。
