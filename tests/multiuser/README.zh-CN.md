# U1 身份与历史归属实测

[English](README.md) · [U0 环境](../../examples/multiuser/u0/README.zh-CN.md) · [地址路由操作](../../docs/zh-CN/Recipient-Route-Operations.md) · [发布条件](../../docs/en/Multiuser-Release-Readiness.md)

本套件以真实 Stargate、Warden、Herald、Traefik、Mailpit 和两个浏览器会话验证 OwlMail 的 SMTP、HTTP、控制库和历史归并组件。使用新建的 `.test` 身份，测试二进制通过专用 build tag 编译。正常 CLI 的多人门禁不变。

## 复现

使用仓库指定的 Go、Python 3.9+、Git、OpenSSL、支持 bcrypt 的 htpasswd、支持 `!override` 的 Docker Compose 和 Linux arm64 或 amd64 容器引擎。需要空闲的 `172.31.86.0/24`。在独占的本地测试机上，从仓库根目录执行以下命令。

```sh
scratch=$(mktemp -d)
git clone --depth 1 --branch v1.8.5 https://github.com/soulteary/stargate.git "$scratch/stargate"
python3 -B tests/multiuser/u1.py --stargate "$scratch/stargate"
```

[运行器](u1.py)只接受上游源码目录，校验[版本和工作树](../../examples/multiuser/u0/versions.json)。首次构建与拉取依赖需要联网。应用和浏览器运行在专用内部网络，服务不发布宿主端口，不挂载已有邮箱。浏览器脚本只处理本轮新建地址的本地通知。程序单独创建项目，结束时删除测试容器、卷、临时配置和本轮构建的 Stargate 镜像。失败或超时返回非零状态。不要上传展开的 Compose 配置、浏览器状态、用户名、验证码和邮件原文。

## 身份状态与历史可见性

以下数字为 A、B 在个人列表中各自可见的邮件数量。两个策略使用分开的邮件目录和控制库。每个策略的收件顺序相同，按邮件 ID、主题集合、总数和归属检查。A 的原地址后续分配给 B，A 改用新地址。B 自己的旧地址保持阻断。

| 检查点 | explicit-history | verified-email |
|---|---|---|
| 登录之前，各投递一封 | 两封均待认领 | 两封均待认领 |
| 缺少可信来源或稳定身份 | 401 | 401 |
| 仅转发 A 的稳定身份和邮箱，缺少验证声明 | A 为空，提示需要验证 | A 为空，提示需要验证 |
| A 完成验证，B 首次携带验证声明访问 | 0 / 0，旧信保留在隔离区 | 1 / 1，A 归并完成，B 直接认领 |
| 各投递一封新信并重新打开服务 | 1 / 1 | 2 / 2 |
| 旧路由阻断，更新 Warden，原登录失效 | 刷新后 401，需重新登录 | 刷新后 401，需重新登录 |
| 两人重新验证，A 新地址已有一封待认领邮件，B 尚未获分配 | 1 / 1，B 显示路由冲突 | 3 / 2，B 显示路由冲突 |
| 将 A 原地址离线分配给 B，再向两个当前地址各投递一封，重新打开服务 | 2 / 2，另三封保留在隔离区 | 4 / 3，七封均有个人归属 |

- [代理配置](u1.py)先清除客户端身份头，只接受真实 ForwardAuth 响应。首次缺少验证声明的分支主动少转发一个字段，用于验证 OwlMail 的处理。目录变更后检查真实的旧会话结果。此处 Warden 身份只有邮箱联系方式，原地址失效或换人后 Stargate 刷新返回 401。两种情况分别验证。
- [浏览器](identity.cjs)使用独立上下文和真实的邮箱验证流程。每次重新验证后，同一用户的身份标识保持不变。重分配后 B 无法读取 A 原有邮件，A 无法读取重分配给 B 的新信，按 ID 请求均为 404。
- [Go 测试](../../cmd/owlmail/multiuser_u1_test.go)在停写后复制完整测试目录，再通过 `recipient-route` 命令处理函数检查路由、生成计划、核对 revision、确认并检查审计。重新打开的范围是同一测试进程内的 SMTP、HTTP、存储和控制库。最终直接检查每套存储均有七封邮件，区分保留和丢失。
- 历史归属无法确认时使用 `explicit-history`。本轮仅用从创建开始一直受测试控制的地址验证 `verified-email` 的历史归并。旧地址重分配前先阻断并核实新持有人，不能用一次当前验证替代整个历史期间的权属证明。

## 证据边界

2026-12-26 在 macOS arm64、Podman 5.8.3、Compose 5.1.4、Go 1.27.5 上执行。浏览器在容器内运行，验证码投至本轮共用的实验 Mailpit。用于生成样本的回环 SMTP 沿用自签名组件测试，不验证生产 CA。没有使用用户真实账号或外部邮件服务。

T02 仍需在目标部署中记录真实身份命名空间、主体 ID 不复用规则、独立邮箱所有权、受信代理边界、地址回收和历史连续性证明。每个策略保留脱敏的角色、阶段、预期与实际、重启前后数量、权限结论和复核人。Phorge 与 Gorge 业务通知的组件实测见 [U2 验收](Notifications.zh-CN.md)。T17 的正式候选制品、完整进程重启和恢复演练需另行验证。
