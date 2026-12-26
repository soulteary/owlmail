# U2 双用户日历通知验收

[English](Notifications.md) · [身份认领](README.zh-CN.md) · [Phorge 业务事件](phorge/README.zh-CN.md) · [多人发布检查单](../../docs/en/Multiuser-Release-Readiness.md)

本轮从 Phorge 创建日历事件开始，经过数据库、通知队列、Gorge 和加密 SMTP，到两位测试用户通过 Stargate 登录的个人收件箱。OwlMail 运行带构建标签的 Go 测试进程，正常二进制继续拒绝多人启动。

## 复跑

使用 [U1 环境](README.zh-CN.md)所列工具，另需 tar。使用独立的 Linux arm64 或 amd64 容器引擎，确保 `172.31.86.0/24` 空闲。U1 与 U2 使用同一测试网段，依次运行。构建时需联网。以下命令从 OwlMail 仓库根目录执行。

```sh
scratch=$(mktemp -d)
git clone --depth 1 --branch v1.8.5 https://github.com/soulteary/stargate.git "$scratch/stargate"
git init -q "$scratch/gorge"
git -C "$scratch/gorge" fetch --depth 1 https://github.com/soulteary/gorge.git e9ca3b7af2cc8914207fc22ffb499f5069d3364c
git -C "$scratch/gorge" checkout -q --detach FETCH_HEAD
python3 -B tests/multiuser/u2.py --stargate "$scratch/stargate" --gorge "$scratch/gorge"
```

[执行器](u2.py)默认获取[固定提交](../../examples/multiuser/u0/versions.json)的 Phorge，也可传 `--phorge` 指向干净的相同提交。本次使用后者。执行器校验源码，构建原版 Gorge 与 Phorge 镜像，再创建全新项目。运行期网络均为内部网络，无宿主机挂载或发布端口。每个策略使用独立数据目录和控制库。身份验证邮件由 Herald 交给实验 Mailpit，业务邮件单独经过唯一的 Gorge SMTP 目标。实验结束时删除本轮容器、卷、本地项目镜像和临时配置。勿公开展开后的 Compose 文件、邮箱内容、验证邮件、凭据或浏览器数据。

## 2026-12-26 的脱敏结果

macOS arm64，Podman 5.8.3，Compose 5.1.4，Go 1.27.5。Phorge 固定在 `e2eab00eb21ee9ff04b66b27ea835673f3e6027b`。Gorge 邮件与文件服务均来自 `e9ca3b7af2cc8914207fc22ffb499f5069d3364c`，构建信息为 `vcs.modified=false`。

每批用原生编辑器分别创建仅 A、仅 B 和 A/B 共同可见的日历事件，核对查询权限和归档任务。单独发给 A、B 各一封，共同事件向每人各发一封。四批合计 12 个事件、12 个成功的发布任务、16 个成功的发送任务和 16 份 ICS。每批排空后才切换 Gorge 的单个目标。另向每套环境发送一封同时含 To 和 Cc 的测试信，复制至两个邮箱，专用于同一 `run_id` 的隔离验证。

| 阶段 | explicit-history，A / B | verified-email，A / B |
|---|---|---|
| 登录前投递 | 各两封待认领 | 各两封待认领 |
| 首次验证后可见 | 0 / 0，旧信保留 | 2 / 2，直接认领 |
| 再投递后可见，含同批次对照信 | 3 / 3 | 5 / 5 |
| A 标记共同事件为已读 | 1 / 0 封已读 | 1 / 0 封已读 |
| A 删除共同事件并清理自己的对照信 | 1 / 3，另有四封旧信 | 3 / 5 |
| 最终存储总数，含待认领 | 8 | 8 |

- [浏览器检查](notifications.cjs)使用两个独立会话。逐封对照信封、事件标识、正文、HTML、原文和 ICS 文件名与字节摘要。解压 ZIP 后逐项比对本人的原文。混合归属批处理返回 404，双方邮件与读状态不变。对方 ID 与不存在的 ID 在详情、原文、HTML、附件、检查、导出及写接口返回相同的状态码与正文。
- 他人的游标返回 400。相同批次的等待仅命中本人的副本，等待对方信封收件人时超时。A 清理后 B 的邮件、附件和未读状态保持不变。[存储检查](../../cmd/owlmail/multiuser_u2_test.go)核对投递账号、匹配收件人、个人归属和两套待认领记录，另比对浏览器不可见的四份 ICS。

## 失败与投递不确定性

[投递对照](controls.py)独立调用原版 Gorge，不计入 Phorge 事件。正常投递为 200，非许可域为 422，TLS 主机名不符与拒绝连接均为 502。两套环境都只配置一个 SMTP 目标，失败未增加副本。使用系统 SMTP 凭据访问个人列表均为 401。

[确认丢失对照](uncertain.py)单独将目标切到一次性的 SMTPS 接收器，允许最多两次重试。接收器收完 DATA 后断开，未返回最终确认。Gorge 返回 502 和 `ERR_OUTCOME_UNKNOWN`，只观察到一次提交。收到此结果或遇到提交中断时，先根据发送记录和收件方证据核对，不自动重发。

## 边界

固定版本的 Phorge 使用 SQL 队列与原版 `bin/worker execute --active` 分阶段运行发布与邮件 worker。外部集群调度、租约、故障重试及目标部署的真实个人邮箱归属仍待核验。此处使用实验账号和共享验证信箱。T02、T16 的部署验收和 T17 的正式候选、重启恢复与门禁评审保持开放。
