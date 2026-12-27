# SIM-01 身份、历史归属、通知与恢复联合预演

[English](README.md) · [身份 T02.1](identity.zh-CN.md) · [历史归属 T02.2](copies.zh-CN.md) · [首封通知 T16.1](delivery.zh-CN.md) · [双人通知 T16.2](calendar_delivery.zh-CN.md) · [投递故障 T16.3](fault_review.zh-CN.md) · [投递路径签认 T16.4](withdrawal.zh-CN.md) · [恢复 T17.1](recovery.zh-CN.md) · [候选冻结 T17.2](freeze.py) · [停写与回退 T17.3](cold_checkpoint.py) · [跨阶段证据复核 T17.4](cross_review.py) · [开放与发布决议 T17.5](maintainer.py)

从仓库根目录开始。只使用[原有 SIM-Orchard 清单](../preflight/mock.json)。公开版本仍默认单机，多人启动保持关闭。此流程不会生成签认或提交发布。

## 离线运行

Python 3.9+ 标准库即可。CI 采用这两项检查，无需程序、网络或账号。

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal
```

首条命令输出 JSON。`offline` 下保留 32 项身份判定、[八阶段双策略对照](policies.zh-CN.md)、SQLite 调度与 MIME 核对、原恢复模型。验证程序要求投递记录、P05 五组证据、七封样本和日历摘要能互相印证。`offline.T17.1` 的程序标签、存储和时钟均为模拟。失败返回非零状态，不打印原始邮件和私有路径。

## 选做本机进程预演

只在独占的隔离环境运行。这里把同机回环连接视为合成代理。需要 Python 的 SQLite、TLS 与 SMTP 支持、可执行临时目录、支持 `req -addext` 的 OpenSSL 和支持 bcrypt 的 Apache `htpasswd`。进程仅绑定 `127.0.0.1`。每次运行都会创建临时系统账号、自签证书和全新存储，结束时清理。不得传入现有数据或生产凭据。

1. 对照程序使用 [P02 隔离构建](../candidate/build-pair.zh-CN.md)的 `gated` 目录。设 `P02_DIR` 为含 `manifest.json` 的绝对路径。复建 P02 需要带 `v0.16.0` 标签的 Git 仓库。
2. 候选程序使用独立 P04 评审源码、Go 1.27.5 和已缓存依赖。在评审源码根目录运行以下命令。macOS ARM64 选 `darwin`，Linux ARM64 和容器选 `linux`。只接受[固定摘要的程序对](loopback.py)，P02 的双策略候选与普通开发构建均不适用。

```sh
platform=darwin
private=$(mktemp -d)
CANDIDATE="$private/p04-$platform-arm64"
GATED="$P02_DIR/gated/owlmail-$platform-arm64"
CGO_ENABLED=0 GOOS="$platform" GOARCH=arm64 GOWORK=off GOPROXY=off GOTOOLCHAIN=local \
  go build -mod=readonly -trimpath -buildvcs=false \
  -ldflags "-s -w -X github.com/soulteary/version-kit/v4.Version=0.16.0-p04-review" \
  -o "$CANDIDATE" ./cmd/owlmail
```

在与程序平台匹配的 ARM64 主机，以非 root 用户执行。

```sh
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

使用本机 Linux ARM64 容器引擎时，也可改用以下命令。构建工具镜像可能需下载 Alpine 依赖。测试阶段禁用外部网络，以 UID/GID 1000 在新建命名卷运行。工具退出时清理本次卷和镜像。仅使用私有测试引擎，禁止推送镜像。

```sh
python3 -B tests/multiuser/volume.py --sim-01 --candidate "$CANDIDATE" --gated "$GATED"
```

## 核对联合结果

- `loopback.T02.1` 核对真实 OwlMail 进程接受合成声明后的行为。A、B 首次绑定均可见 0 封。`after_delivery` 验证 B 的旧权限与同一封通知。
- `loopback.T16.1` 跟踪一次独立消费和一次隐式 TLS 投递。`SIM-Delivery-01` 唯一对应 `SIM-Copy-B-01`，补回写后无重发。其余六封使用 STARTTLS 构造原场景。调度器、目录、代理和 PHP 回写均属模拟。
- `loopback.T02.2` 仅运行 `explicit-history`。[十个存储检查点](copies.zh-CN.md)追踪真实副本 ID 和原文字节。[两次停写和三条操作审计](routes.zh-CN.md)确认 A 换到 A2、B 接手 A 原址的未来投递，B 原址继续阻断。`verified-email` 只用于离线比较，评审进程须拒绝该策略。
- `loopback.T17.1` 复验恢复、重启和独立回退。每次均按新路由复查邮件与操作记录，并以原系统账号通过 SMTPS 认证与 `NOOP` 检查。
- `loopback.T17.3` 串联停写、冷备、恢复、重启及独立回退。停写后在分支新增的一封邮件仅离线保全，用户仍不可见。
- `loopback.T17.4` 在同一平台核对身份、投递、候选和恢复记录。在下文另行汇合两平台结果。
- `loopback.T17.5` 区分书面选择、授权范围和假设路径。本次唯一选择是维持关闭。
- 只对当前实验程序和临时目录计时。`target_tested=false`、`pilot_approved=false`、`release_approved=false`、`public_gate=keep_closed` 必须保留。实际独立控权、部署调度器、存储系统、操作责任人和恢复目标仍需分别验证。

## 如何复核 T02.2

首次登录前只读存储，避免提前创建个人箱。其余九个阶段检查双方个人箱、详情和不可见副本的原文。改绑完成后，分别使用未验证的原址声明和已验证的新址声明重读。同一主体看到的副本 ID 必须一致。B 对 A 原址的旧信既看不到列表，也无法读取详情或原文。

| 检查内容 | JSON 位置 | 预期结果 |
|---|---|---|
| 历史策略 | `offline.T02.2.policies` | 主策略 A/B 各 2 封，隔离 3 封。仅作对照的策略因原有连续控权证明可见 4/3，隔离 0 封 |
| 当次访问 | `loopback.T02.2.access` | 绑定后 0/0，首次重启 1/1，改绑前后仍为 1/1，最终重启 2/2，隐藏副本返回 404 |
| 路由修订 | `loopback.T02.2.audit.transitions` | A、B 原址分别 2 → 3，随后 A 原址 3 → 4。两次备份均与原始快照匹配 |
| 逐封追溯 | `loopback.T02.2.history.copies` | `SIM-Copy-A-01` 的收件修订号为 2，原箱仍归 A。同一路由上的新信 `SIM-Copy-B-02` 使用修订号 4，归 B |

原有历史模型先记 A 的首封新信，再记 B 的首封新信。联合演练沿用 T16.1 的投递顺序，先检查 B 的日历通知，再补入 A 的样本。两封都在首次重启前到达。通过固定样本代号、收件路由和正文摘要逐封对应，时间戳不用于判定归属。

## 如何复核 T02.3

先对照[双方邮箱](participants.zh-CN.md)和[身份和代理负责人](authority.zh-CN.md)的四份记录，再看[独立复核](scope.zh-CN.md)的范围与复验条件。

- `offline.T02.3.scope` 仅适用于本轮 `SIM-01` 与 `SIM-Config1`，覆盖两名模拟用户、三条样本路由和 `explicit-history`。模拟声明的 24 小时寿命不能用作目标部署的审批期限。
- `loopback.T02.3.scope` 必须与离线范围一致，只有来源标记不同。程序核对两个角色的观察结果、两位负责人的记录及四项前置任务。`sources` 和 `review_sha256` 用于复算摘要，不能替代人工签名。
- `historical_controls` 保留原模型的 9 个反例，`blocked_controls` 记录本次拒绝的 12 种不一致。`scope.retest_by_change` 把五组复验规则展开到 24 个变更项。
- `decision.target=not_signed`。模拟通过后仍须在获准环境独立核实身份和代理，取得参与者、负责人和复核人的真实记录。

## 如何复核 T16.2

T02.3 和 T16.1 通过后，使用改绑后的两条有效路由，重新创建邮件目录、控制库和模拟发件箱。原有七封样本留在上一轮。T16.2 只运行 `explicit-history`，沿用原模型的 E 组。首登前后各创建 A 私有、B 私有、共同事件各一个，共 6 个事件、8 封通知和 8 份 ICS。另发一封无附件的 To/Cc 对照信，生成两个副本。

| 核对位置 | 验收结果 |
|---|---|
| `offline.T16.2.calendar` | [业务事件与调度账本](calendar_delivery.zh-CN.md)逐封关联发布、通知、租约、一次尝试、收件副本及修订 2 的回写 |
| `loopback.T16.2.checkpoints` | [存储检查](notification_store.py)核对两条初始路由、首次绑定审计和七个阶段。首登后可见 0/0，第二批到达后 2/2，加入对照后 3/3 |
| `loopback.T16.2.personal` | [个人 API](personal_notifications.zh-CN.md)检查正文、原文、ICS、ZIP 和权限。A 标记共同通知已读后双方已读 1/0，删除后可见 2/3，清理自己的对照信后 1/3 |
| `loopback.T16.2.browser` | 选做[双人浏览器核对](browser_notifications.zh-CN.md)。在原本机命令末尾加 `--browser`。未执行时为 `null` |
| `loopback.T16.2.final` | 停机及重启后保留 8 份副本，其中 4 份隔离、A 有 1 份、B 有 3 份。核对余下的 7 份 ICS 和两份已删除副本的目录清理 |

原文保持虚构域 `orchard.test`。本机 SMTP 信封按 T02.3 的映射投递到 `example.test`。新库的路由修订从 1 开始，两人首次绑定后为 2。用原文摘要和各自的信封收件人定位对照信的两个副本。

`calendar` 内的身份复核和首封摘要关联离线任务。`loopback.T16.2` 外层另行关联本平台的 T02.3 和 T16.1。`local_process=true` 表示实际运行本机程序。上游系统仍为模拟，`target_tested=false`。公开 CI 只执行离线任务。

## 如何复核 T16.3

联合命令在 T16.2 完成后自动执行。仅运行这部分的离线单元测试时使用 `python3 -B -m unittest discover -s tests/multiuser/rehearsal -p 'test_fault*.py'`。本机预演重新创建空邮件目录和控制库，A 使用 A2、B 使用 A 的原地址。两人先完成验证。T16.2 的八份留存副本不计入 T16.3。

| 结果位置 | 核对内容 |
|---|---|
| `offline.T16.3.recovery` | [调度账本](fault_ledger.zh-CN.md)按场景重开独立 SQLite 文件，检查租约、重试时点、提交时的快照、回写和归档 |
| `loopback.T16.3.transport` | [投递边界](fault_transport.zh-CN.md)逐项区分本机观察和模拟故障。14 次主矩阵逻辑尝试中，7 次提交 DATA 得到 250 |
| `loopback.T16.3.receiver` | [收件观察](fault_inbox.py)按尝试检查个人 API，停机核对原文、ICS、收件信封及归属，重启再读。A 为 0 封，B 为 7 封 |
| `offline.T16.3.review` | [独立对账](fault_review.zh-CN.md)保留原始 `unknown` 和另行记录的模拟处置，核对主矩阵差异与独立阻断对照 |

`cases` 只含 F01–F12 的 148 条时间线记录。`unresolved_control` 单列 F13 的 12 条记录。F06、F07 各有一份收件副本，F08 有明确的模拟拒收证据。F13 同样没有副本，但没有拒收证据，必须保持隔离。上述四笔均只尝试一次，无自动补发。

模拟租约、退避、提交超时和观察期为 15、30、120 和 180 秒。时间线不代表真实耗时。本机故障预演不修改系统网络、实际调度器或生产数据。`--browser` 仍只扩展 T16.2。真实联调、处置人签认和补发审批均须另行完成。

## 如何复核 T16.4

[投递路径复核](delivery_decision.py)沿用同一次联合命令的 T02.3、T16.1、T16.2 和 T16.3。先复核 SIM-U0 源码版本引用和[既有撤回记录](../preflight/delivery_review.py)。本次仅计入 `explicit-history` 的八封业务通知。旧记录中的十六封包含另一项策略的离线对照。

| 结果位置 | 核对内容 |
|---|---|
| `offline.T16.4.drill` | [暂停与撤回](withdrawal.zh-CN.md)阻止新建和领取，重开库后只允许一笔未来任务走旧路径。四笔原生任务保留原编号和消费者归属，两项待回写清零 |
| `loopback.T16.4.sources` | 本机程序与同一轮前置记录的摘要。复核十四个收件观察点和七份副本，F13 仍为独立离线对照 |
| `loopback.T16.4.roles` | [三方模拟记录与值守](delivery_roles.zh-CN.md)核对相同证据。F06、F07 确认已收，F08 有拒收证据，三笔保留 `unknown`。F13 阻断该次决议且没有签认记录 |

从 T16.4 对象中移除 `roles`、`evidence_sha256`、`review_sha256`，按 `signoff._digest` 复算当轮证据。三方记录都应引用同一摘要。仅移除 `review_sha256` 即可复算完整记录摘要。各平台的程序和观察不同，摘要分别计算。

本步骤使用临时 SQLite，不新增 SMTP 投递。真实调度器、旧路径审批、目标源码、值守人员和真人签认仍须另行核实。`target=not_signed`，`live_switch=false`。

## 如何复核 T17.2

在仓库根目录运行本页的联合命令。[候选复核](freeze.py)先校验同一轮 T02.3、T16.4、T17.1 及其前置任务。`offline.T17.2.historical` 保留 T17.0 的文本样本，`lab_profile` 列出固定实验程序的构建参数和预期摘要。离线运行不会执行程序或连接服务。

按本页方法从隔离评审源码构建 P04 后，可在相同平台用以下命令读取两份程序的构建信息。`platform` 取 `darwin` 或 `linux`。检查程序只调用 Go 读取构建信息，核对程序摘要、平台、工具链及测试标签。P04 使用 `-buildvcs=false`，提交与树必须由独立的源码清单和重建比对提供。

```sh
python3 -B tests/multiuser/rehearsal/freeze_manifest.py --platform "$platform/arm64" --candidate "$CANDIDATE" --gated "$GATED"
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p 'test_freeze*.py'
```

`loopback.T17.2.observed_program` 记录本机实际运行的程序对。`load_result` 来自新的[并发样本](freeze_load.py)。四轮各两名并行发送者，每封用 STARTTLS 提交给 A 和 B，附件为 64 KiB。八次提交共十六份副本，逐一核对原文、附件、未读状态、对方不可读与重启后记录。时间包括建连、TLS 和认证，文件字节按每轮结束时抽样。样本规模由本地预演选取，实际容量与超时门槛仍需部署方定义。

另行核对[个人 API、目录和浏览器](api_check.zh-CN.md)、[原生容器与 OCI](image_check.zh-CN.md)及[单机升级与独立回退](standalone_check.zh-CN.md)。每份记录必须匹配平台和候选摘要。旧版本、P02 对照、P04 评审程序和正式候选必须区分。`release_candidate_frozen=false`，真实目标签认、镜像发布、部署及多人入口均未开启。

## 如何复核 T17.3

上文两种 `run.py` 命令均自动执行[停写、恢复与回退预演](cold_checkpoint.py)。无参数时检查 `offline.T17.3.model`。[SIM-01 模型](cold_model.zh-CN.md)从 12 份索引副本开始，清理过期邮件后剩 11 份。基础备份留下 60 秒缺口。计入离线保全的一份新增副本和一次投递尝试后，模拟 RPO 为 0 秒。RTO 720 秒、停写 960 秒也来自模拟时钟。

同时传入 `--candidate` 和 `--gated` 时，另查 `loopback.T17.3.lab`。本机程序使用独立的七封邮件检查点。

| 字段 | 核对内容 |
| --- | --- |
| `inventory`、`checkpoint` | SQLite 模拟调度器阻止创建和领取任务。先确认在途尝试为零，再关停服务。七封邮件中 A、B 各已读一封。 |
| `backup`、`controls` | [冷备](cold_vault.zh-CN.md)单独保管密钥材料。五组损坏副本均须在启动前被拒。 |
| `recovery`、`rollback` | 从同一份归档独立恢复三次，第一份用于分支新增投递，第二份用于恢复后重启，第三份用于回退验证。全局上限为八封，已有七封时一次新增两份副本，恢复和回退两处均须返回 SMTP `451`，整笔拒绝。 |
| `delta`、`measurement` | 将[增量邮件](cold_delta.zh-CN.md)与唯一一次结果为 `unknown` 的尝试核对。本机实测耗时与离线模拟时间分开看。 |

**用户邮箱仍缺一封邮件。** 该邮件已离线保全，未导入、未自动重发。入口保持关闭，等待复核。

## 如何复核 T17.4

**第一步，在同一轮核对证据。** `run.py` 无参数时自动生成 `offline.T17.4`。公开 CI 只运行这一层离线核对。传入固定的 `--candidate` 和 `--gated` 后，同一份 JSON 还会包含 `loopback.T17.4`。

- `sources` 关联十项前置任务，`records` 关联七份模拟角色记录。检查环境、批次、配置和清单是否一致。
- `identity` 对照[身份来源与历史归属](qa_identity.zh-CN.md)。`delivery` 复核[通知、回写与收件记录](qa_delivery.zh-CN.md)。F13 证据不齐，保持单独隔离和阻断。
- `recovery` 核对[程序与恢复检查点](qa_recovery.zh-CN.md)。沿用 T17.3 的结论，增量已在实验中离线保全，未导入，用户仍缺一封。`blocked_controls` 记录反例被拒的环节，`target_rechecks` 列出需要在真实环境重验的事项。

**第二步，离线汇合双平台证据。** 使用[汇合脚本](qa_packet.py)前，先将下列变量设为对应文件的路径。

| 变量 | 输入 |
| --- | --- |
| `MANIFEST25`、`REPORT26` | 归档原件 `OwlMail-Batch25-Manifest.json` 和 `OwlMail-Batch26.json`。前两份文件按原始字节核验，请勿重新排版。 |
| `DARWIN_JSON` | 本批 macOS ARM64 的完整 `run.py` 标准输出，使用固定程序对并加 `--browser`。 |
| `LINUX_JSON` | 本批 Linux ARM64 的完整 `volume.py --sim-01` 标准输出，使用对应程序对及临时卷，运行用户为 `1000:1000`。 |

```sh
python3 -B tests/multiuser/rehearsal/qa_packet.py --manifest "$MANIFEST25" --previous "$REPORT26" --darwin "$DARWIN_JSON" --linux "$LINUX_JSON"
```

只保留成功运行的完整输出。缺项、来源错配或复算失败时，本次汇合结果作废，退回对应任务重验。`simulation=consistent` 只说明模拟证据一致。`SIM-QA` 是模拟角色，`human_review=false`、`target=not_signed`。本步骤不能批准候选、试点、发行、部署或恢复服务。

## 如何复核 T17.5

**本次模拟书面决议是维持关闭。** `run.py` 在 T17.4 之后生成 `offline.T17.5`，传入固定程序对时还会生成 `loopback.T17.5`。检查[维护者决议](maintainer.py)中的 `written.choice=keep_closed`。T02、T16、T17 的真实签认均为空。`written.authorization_records` 将候选、试点、发行、部署分开记录，四项均为 `not_granted`，范围及真人签名均为空。

- `handoff` 按[交接规则](decision_input.zh-CN.md)复算本轮 T17.4。F13 保持隔离，备份后的增量仍未导入，用户缺一封。禁止自动重发或恢复服务。
- `hypothetical_paths` 列出[三种决议路径](decision_paths.zh-CN.md)。`keep_closed` 不启动后续动作。`limited_pilot` 只推演两人先登录再投递，止于 A01。`public_open` 还需完成试点、核验分发和制品、另行明确部署范围，再按两人、一个组、获准范围逐步复核。`SIM-Maintainer` 和 `SIM-Deploy` 仅为模拟角色。
- `stop` 列出[停止和复验条件](decision_stop.zh-CN.md)。身份、投递、制品或存储变化须退回相关任务。出现异常先停止扩展并保全现场。复验后仍需独立复核与重新决议。

**汇合本批记录。** `qa_packet.py` 仍接受原有 T17.4 报告，遇到新增决议会复核 T17.5。运行[决议汇合脚本](decision_packet.py)时，沿用上节的 `MANIFEST25` 和 `REPORT26`，另将 `PACKET27` 设为 `OwlMail-Batch27-Packet.json` 的路径，`REPORT27` 设为 `OwlMail-Batch27.json` 的路径。四份归档均须保留原始字节。按上节平台条件生成本批带 T17.5 的 `DARWIN_JSON` 和 `LINUX_JSON`，前者使用 `--browser`，后者使用 `volume.py --sim-01`。

```sh
python3 -B tests/multiuser/rehearsal/decision_packet.py --manifest "$MANIFEST25" --previous "$REPORT26" --packet "$PACKET27" --report "$REPORT27" --darwin "$DARWIN_JSON" --linux "$LINUX_JSON"
```

汇合失败时，退回受影响的任务并重新取证。汇合成功仍只验证模拟决议一致。真实环境须按 `written.target_rechecks` 逐项复验，A01 和 A02 均待单独明确批准。
