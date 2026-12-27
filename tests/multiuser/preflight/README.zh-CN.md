# 多人模式准备检查与离线模拟

[English](README.md) · [身份与归属 T02.0](identity.zh-CN.md) · [通知链路 T16.0](delivery.zh-CN.md) · [制品与恢复 T17.0](release.zh-CN.md) · [SIM-01 联合预演](../rehearsal/README.zh-CN.md)

**先用虚构的 SIM-Orchard 走一遍。** 只需 Python 3.9+ 标准库。在 OwlMail 仓库根目录运行以下命令，无需服务、网络、容器、账号或现有邮件。

```sh
python3 -B tests/multiuser/preflight/demo.py
```

[演示](demo.py)固定读取 [SIM-01](mock.json)，不接收其他输入。[内存模型](orchard.py)模拟两位参与者、一次日历通知和一次恢复。成功退出时，JSON 中的 `inventory.status` 为 `mock_consistent`，`blocked_controls` 列出 9 个被拦截的反例。

| 线索 | 查看输出 | 预期 |
|---|---|---|
| A 换址后，原址改绑给 B | `simulation.identity.stages` 和 `owners` | `explicit-history` 下，首登验证后 A / B 可见 0 / 0，收到新信后 1 / 1，改绑再投后 2 / 2。另 3 封隔离。A 的旧信仍归 A |
| A 邀请 B，投递成功后回写中断 | `simulation.delivery` | 只跟踪 B 的 `SIM-Copy-B-01`。`accepted` 修订号 2，补回写后待回写标志清除，总尝试数 1 |
| 恢复后再次重启 | `simulation.recovery` | 7 封邮件、1 条受跟踪的投递记录及其唯一副本，归属和摘要保持一致。`timing_measured` 为 `false` |
| 一次只改变一个条件 | `blocked_controls` | 共用验证箱、复用主体 ID、仅 legacy、手动消费、缺账本、主库不一致、允许备用外发、构建可发布、恢复覆盖源，均被阻断 |

模型在内存中序列化状态并校验摘要。真实登录、代理、地址冲突响应、调度与租约、SMTP、ICS 和存储性能由后续部署验收验证。模拟摘要来自测试文本。RPO 0 秒和 RTO 900 秒只是模拟目标。CI 只使用仓库内的示例与测试数据。

## 第十七批 · 联合盘点

在完整源码树中执行以下命令。第一条只核对身份与投递。第二条汇总五项准备工作，在临时目录复用 SIM-01 的恢复演练。两者都只使用固定模拟数据，支持 Python 3.9+，需要 SQLite 和 POSIX 文件权限。

```sh
python3 -B tests/multiuser/preflight/inventory_mock.py
python3 -B tests/multiuser/preflight/batch17.py
```

| `tasks` | 结果怎么读 |
|---|---|
| P01 | [历史预演与目标索引](evidence.zh-CN.md)分开校验。三项历史结论均为 `not_signed`，目标证据只在受限位置登记 |
| P02 | 不提供程序时为 `not_supplied`。按[双构建说明](../candidate/build-pair.zh-CN.md)使用 `--pair` 才核对四个本地程序，不会运行它们 |
| T02.0 | [模拟归属](identity.zh-CN.md)为 A、B 各 2 封，另 3 封隔离。两条独立验信路径是模拟假设 |
| T16.0 | [调度对照](delivery.zh-CN.md)区分 U2 的 `legacy`、模拟的 `native` 与未知的目标模式。N01–N04 仅在目标确有缺口时启用 |
| T17.0 | [存储计划](release.zh-CN.md)记录模拟停写窗口、恢复目标、检查点及回退。两份历史文本和 P02 实物分别记录，均不代表目标制品已冻结 |

成功只表示模拟核对完成。公开服务门禁保持关闭，报告不含目标凭据、授权或真人签名。

## T02.1、T16.1、T17.1 联合预演

在 Linux 或 macOS 使用带 `sqlite3` 的 Python 3.9+，临时目录须支持 POSIX 文件权限。运行[联合预演](rehearse.py)只使用原始 SIM-01 清单和临时数据。清单不匹配、输入额外参数或任一步核对失败都会返回非零状态，不输出部分成功报告。

```sh
python3 -B tests/multiuser/preflight/rehearse.py
```

| 查看 JSON 中的 `tasks` | 核对内容 |
|---|---|
| [T02.1 身份](identity.zh-CN.md) | 32 个合成场景覆盖代理、当前邮箱验证、证据过期、换址与冲突。`verified_routes` 保存邀请发出时 A、B 的两条路由 |
| [T16.1 投递](delivery.zh-CN.md) | 后台线程消费临时 SQLite 任务。检查 `SIM-Copy-B-01` 仅尝试一次、只回写修订号 2。源和收件副本的正文、ICS 字节应相同 |
| [T17.1 恢复](release.zh-CN.md) | 把本次投递记录与原七封信模型核对，再将 7 封正文、1 份 ICS 和 1 份控制记录恢复至新目录并单独回退。`reconciled` 汇总恢复状态摘要、附件摘要与收件人 |

演示在本地读写临时文件，使用模拟时钟，不测量生产恢复耗时。没有访问真实身份、调度或 SMTP 服务。`target_tested` 和 `release_approved` 均为 `false`。运行 [Python 回归](test_rehearse.py)可核对不一致的路由、投递回执、归档或附件会使预演停止。

在完整源码树中可追加运行 [Go 对照测试](../../../internal/api/orchard_rehearsal_test.go)。需要仓库指定的 Go 工具链及竞态检测支持。测试自动读取本轮预演结果，在进程内对照 10 个个人 API 状态，检查地址归属、历史隔离、收件人可见性及控制库不可用时的行为。它不启动监听服务。CI 执行两组测试并保留独立的 U0 配置检查。

```sh
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardRehearsal$' ./internal/api
```

## T02.2 历史归属与地址回收

同一批 7 封信分别写入两套独立的临时存储。A 原址改绑给 B 后，A 之前收到的邮件仍归 A。原清单的 `explicit-history` 最终为 A、B 各 2 封，另有 3 封隔离。只有增加虚构的连续归属证明后，`verified-email` 对照组才会把 3 封历史分给原持有人，最终 A 有 4 封、B 有 3 封。

第一条命令生成 [8 个阶段的逐封对照](history.zh-CN.md)。第二条在完整仓库中用 Go 存储和个人 API 复核。两条命令均无需启动外部服务。

```sh
python3 -B tests/multiuser/preflight/history.py
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardHistory$' ./internal/api
```

## T02.3 身份适用范围签认预演

[签认预演](signoff.zh-CN.md)重新生成身份矩阵与改绑记录，分别核对 A、B 的模拟确认和代理配置，再运行 9 个阻断反例。结果仅覆盖 `SIM-Team` 的两个主体、三个样本地址和 `explicit-history`。检查 `decision.target` 为 `not_signed`、`scope.approved_policies` 为空。预演不会产生真人签名或部署授权。

```sh
python3 -B tests/multiuser/preflight/signoff.py
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardSignoff$' ./internal/api
```

## T16.2 至 T17.5 通知、撤回和恢复

可直接运行第三条命令重建整套模拟。前两条便于定位差异，最后一条需要 Go 和项目依赖。所有命令均在仓库根目录执行。

```sh
python3 -B tests/multiuser/preflight/dispatch.py
python3 -B tests/multiuser/preflight/delivery_review.py
python3 -B tests/multiuser/preflight/release_review.py
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardNotifications$' ./internal/api
```

- **T16.2** 使用轮换后的新地址和两套空邮箱。每种策略首登前后各 3 个日历事件、4 封通知与 4 个 ICS。`explicit-history` 与仅供对照的 `verified-email` 在首登后分别可见 0/0、2/2 封。另加 To/Cc 对照信，A 读取并删除自己的共同事件副本再清理对照信，最终为 1/3、3/5。前者另有 4 封隔离历史。Python 校验 MIME、ICS、ZIP 和只读重开，Go 用临时存储与个人 API 复核可见范围和副本隔离。
- **T16.3 至 T16.4** 在临时 SQLite 账本重放 12 条故障时间线。租约、退避、提交超时、观察期分别为模拟的 15、30、120、180 秒。3 笔 `unknown` 保留原状态，其中 2 笔有副本，1 笔确认未接收。任何补发需单独审批并关联新编号。额外的证据不足样本必须隔离并阻断。模拟停产后，仅新信切回 `legacy`，原有 4 笔仍由原生消费者和账本处理。
- **T17.2 至 T17.3** 重验两份文本样本的摘要。它们不是程序或镜像。停写后在临时目录恢复 26 个文件，核对原 7 封归属、地址修订和投递检查点，重启与回退均使用独立副本。基础备份缺 60 秒。计入已核清、离线保留的 1 封新信和 1 条尝试记录，模拟 RPO 为 0 秒，RTO 为 720 秒。未导入增量，未实测目标介质。
- **T17.4 至 T17.5** 使用[固定的 v0.16.0 摘要](sim-01.v0.16.0.json)复现历史决议 `keep_public_gate_closed`。当前源码和公开门禁由独立测试校验。预演不接受真实输入，未联调、签认或发布。

## 登记目标环境

1. 把[空白模板](target.example.json)复制到仓库外的受限位置。保留 `kind=target`、全部键和层级。每一份对应一个环境、批次、平台和交付形式。未知值用 `null`。请勿复制模拟材料作为部署证据。
2. `common` 记录环境、批次、配置修订、独立复核人和目标 OwlMail 代号。`*_ref` 是区分大小写的资源、角色或受限记录编号。使用 2–64 位英文字母、数字、短横线或下划线，首位字母。`SIM-` 预留给模拟。相同对象使用同一个代号。实际材料由各负责人按上方三份手册留存。不要填写姓名、真实邮箱、连接串、请求头、凭据或邮件。
3. 对照下表填表。布尔值 `true` 代表责任人确认该项，`false` 记录明确缺口。程序只能核对声明的一致性，无法验证引用背后的事实。
4. 将受限副本的路径传给[校验器](check.py)。下方第一条命令故意使用空模板，预期退出码 1。第二条运行离线回归。

```sh
python3 -B tests/multiuser/preflight/check.py tests/multiuser/preflight/target.example.json
python3 -B -m unittest discover -s tests/multiuser/preflight
```

| 任务 | 填写规则 |
|---|---|
| T02.0 | A/B 主体和验信渠道分别独立，验信不依赖待认领箱。策略为 `explicit-history` 或 `verified-email`，后者需 `history_continuity_ref`。两者均需当前控权 |
| T16.0 | 填实际 `legacy` 或 `native`。只有旧路径时登记 `native_gap`，另估接入工作量。三处主库代号一致，收件域与 T02.0 一致。只允许一个指向 `common.inbox_ref` 的隐式 TLS 后端 |
| T17.0 | `platform` 使用 `os/arch`，`format` 为 `binary` 或 `oci`。分别登记候选和对照的程序 SHA-256，填写 64 位小写十六进制。OCI 另填两份平台清单摘要，镜像索引等细节留在 `manifest_ref`。仅程序交付时平台清单摘要留空 |
| T17.0 恢复 | `runtime_uid`、`runtime_gid` 和 RPO 为非负整数，RTO 为正整数，时间目标单位为秒。停写起止采用 UTC 如 `2027-01-10T02:00:00Z`。存储类型用简码。邮件根、外部控制库、备份介质、隔离恢复目标及回退副本分别使用不同资源代号，另由运维核实物理隔离 |

退出码 `0` 表示模拟清单自洽，或目标材料可交人工复核（`needs_human_review`）。`1` 表示缺项或阻断，查看 `missing` 和 `blocked`。`2` 表示文件、结构或字段无效，检查 `invalid` 或模板。校验输出不回显输入值。三项均需人工复核后才可安排各自后续工作。[既有评审](../review.json)和[公开门禁](../../../internal/config/mode.go)保持不变。
