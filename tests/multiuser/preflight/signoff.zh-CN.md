# T02.3 身份适用范围签认预演

[English](signoff.md) · [准备检查](README.zh-CN.md) · [身份契约](identity.zh-CN.md) · [历史归属](history.zh-CN.md)

**本次结论为模拟通过，目标部署未签认。** `SIM-Team` 中的 `SIM-A`、`SIM-B` 仅演练 `explicit-history`。`orchard.test` 是虚构域，只覆盖下表三个地址。`verified-email` 依赖单独构造的连续归属证明，排除在签认预演的适用范围之外。

从[联合预演](../rehearsal/README.zh-CN.md)查看当次四份角色记录与[适用范围](../rehearsal/scope.zh-CN.md)。`TestOrchardSignoff` 同时校对原模型和联合离线结果。

| 样本地址 | 初次验证后 | 两次停写之间 | 改绑后 |
|---|---|---|---|
| `a@orchard.test` | A | 阻断。B 验证后仍冲突 | 仅未来投递给 B，修订号 4 |
| `a2@orchard.test` | 尚未使用 | A 重新验证后绑定 | 仅未来投递给 A，修订号 2 |
| `b@orchard.test` | B | 阻断 | 继续拒收，修订号 3 |

## 复现

在仓库根目录执行。第一条命令使用带 SQLite 的 Python 3.9+，只读取内置 [SIM-01](mock.json)，使用临时数据库。第二条需要仓库的 Go 工具链和竞态检测支持。两条命令均不启动外部服务。

```sh
python3 -B tests/multiuser/preflight/signoff.py
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardSignoff$' ./internal/api
```

[预演程序](signoff.py)退出 0 时输出一份完整 JSON。证据不匹配或反例意外通过时退出 1，传入参数时退出 2。失败时不输出部分结果。`source_sha256` 分别固定 T02.1 的身份对象和 T02.2 的完整输出，摘要输入为 `json.dumps(value, sort_keys=True).encode()`。若模拟基线变化，先复核变化涉及的身份、邮件和适用范围，再更新对应摘要。

## 阅读记录

| 字段 | 复核重点 |
|---|---|
| `identity_source`、`identity.cases` | [32 个身份场景](identity.zh-CN.md)包含当前控权、过期、换址、冲突和控制库错误。旧证明失效后只能读取原有个人信件。`SIM-Existing-A` 是单独的对照样本 |
| `ownership` | 逐封核对 7 个 ID 和正文 SHA-256。改绑前后 5 封的归属不变，`not_delivered` 表示尚未投递，`isolated` 表示隔离。重开后 A、B 各 2 封，另 3 封隔离。`audit` 保留两次阻断和一次改绑的引用 |
| `participants` | [两份模拟记录](participant_mock.py)分别比对预期与观测。A 使用 `SIM-BoxA`，B 使用 `SIM-BoxB`，均独立于 `SIM-Owl`。每人可见 2 个 ID，另 5 个不可见。`human_confirmed=false` |
| `proxy` | [代理复核](proxy_mock.py)对照 7 个身份场景和 3 项转发行为。仅信任私有连接来源，后端只允许指定代理访问。先移除外来身份头，仅在成功后复制 `X-Auth-User`、`X-Auth-Email`、`X-Auth-Email-Verified`。失败或超时不转发 |
| `scope`、`decision` | [适用范围](scope_mock.py)列出负责人、独立复核角色及复验条件。`simulation=rehearsal_passed` 与 `target=not_signed` 同时成立。真人签名和真实批准策略为空，公开门禁关闭 |

`blocked_controls` 逐一改变一项输入。ID 可复用、共用验信箱、负责人自审、旧声明新增权限、超时仍转发、历史误认领、跨箱可见、改绑审计缺失和挪用对照证明，均应被拒绝。

[Go 对照](../../../internal/api/orchard_signoff_test.go)用 OwlMail 实际身份校验代码核对两人换址前后的合成声明和策略常量。私网隔离、目录刷新与两人独立控权仍是模拟假设。[U0 配置检查](../../../cmd/owlmail/multiuser_u0_test.go)另行检查实验配置。旧的[评审记录](../review.json)保持原样。

## 目标环境须另立记录

以下为受限记录提纲。使用新环境及运行编号，不要将模拟值复制为目标证据。只对外提供脱敏编号与结论，原始登录材料和邮件留在受控环境。

| 责任人 | 独立留存的目标证据 |
|---|---|
| 身份负责人 | 目录、版本、配置修订、namespace、ID 生命周期、允许的域及映射、当前验证来源与有效期 |
| 参与者 A、参与者 B | 分别记录独立控权、换址前后本人可读和不可读的样本号、验证时段、异常及各自的确认时间 |
| 平台及邮件运维 | 私有代理与后端配置、失败及超时行为、旧会话失效、实际投递与拒收、两次停写备份、改绑审计及完整重启 |
| 独立复核人 | 核对同一批次的全部引用、未决项、允许及排除的策略、适用边界、复验条件、复核结论与时间 |

当前控制权不明时停止签认。历史连续性未知时，保留 `explicit-history` 并单独排除 `verified-email`。按 `scope.retest_rules` 合并所有命中规则。身份源、代理、地址映射、回收规则或策略变更后，重验 T02 与依赖身份的 T16、T17。调整 namespace 时另查旧邮箱归属。真实验收仍需独立签认，后续候选和发布另行决定。
