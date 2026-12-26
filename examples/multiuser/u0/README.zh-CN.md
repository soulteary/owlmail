# U0 双用户联调准备

[English](README.md) · [多人部署预览](../README.zh-CN.md) · [固定版本](versions.json)

本例让两个独立的测试身份经过 Warden、Herald 和 Stargate 的邮箱验证，在代理下游检查 A/B 身份及验证声明。使用本机专用 Mailpit 接收验证邮件。业务通知另有 Phorge、Gorge 与 OwlMail 配置，暂不启动这三个服务。生产 CLI 的多人门禁保持关闭。

## 初始化

在单人使用的隔离机器上，从 OwlMail 仓库根目录执行。需要 Git、Python 3.9+、OpenSSL、支持 bcrypt 的 htpasswd、Go 和支持 `!override` 的 Compose v2.24.4 或更高版本。使用干净的 shell，避免继承其他项目的 Compose、SMTP 或身份变量。预留 `172.31.86.0/24` 和回环端口 18088、18025。端口冲突时在生成命令中指定 `--port` 和 `--mailbox-port`，访问地址随之调整。

```sh
scratch=$(mktemp -d)
git clone --depth 1 --branch v1.8.5 https://github.com/soulteary/stargate.git "$scratch/stargate"
OWLMAIL_STARGATE_SOURCE="$scratch/stargate" go test -count=1 -tags multiuser_u0 \
  -run '^TestMultiuserPreparation$' ./cmd/owlmail
python3 examples/multiuser/u0/prepare.py --stargate "$scratch/stargate" \
  --out "$scratch/lab" --named-volumes
cd "$scratch/lab"
docker compose config --quiet
docker compose build stargate
COPYFILE_DISABLE=1 tar -C state -cf - users.json routes.yml provider-ca.pem \
  local-smtp/smtp-cert.pem local-smtp/smtp-key.pem | docker compose run --rm --no-deps -T stage
docker compose up -d --wait --wait-timeout 120
```

生成器校验 Stargate 提交和干净工作树。输出目录必须是两个仓库外的新目录。失败后保留现场排查，改用新路径重试。程序不会覆盖已有环境。最后生成的 `prepared.json` 只表示配置已准备。CI 仅运行上面的 Go 测试，检查两种挂载方案、配置读取、账号匹配、临时控制库、离线 doctor 和门禁，无需启动容器。

示例采用命名卷，适合宿主私有目录无法直接挂载的桌面虚拟机。一次性 stage 容器无网络，只复制列出的五个文件，业务容器只读挂载。不要重复执行 stage。Linux 也可省略 `--named-volumes` 和整个 tar 管道，使用上游的只读绑定挂载。始终保留私钥 0600 和私有目录 0700。避免共享 `.env`、Compose 展开结果、邮件、验证码、浏览器记录和访问令牌。

## 验证第一条路径

1. 在两个独立浏览器配置文件中打开 [登录入口](http://hello.test.localhost:18088)。分别使用 `a@example.test`、`b@example.test`。每个环境单独生成身份 ID，重启或恢复同一环境要保留原目录。
2. Herald 经 STARTTLS 投递到[本机 Mailpit](http://127.0.0.1:18025)。分别确认收件人后在对应会话完成登录。Mailpit 只供这次演练的操作者使用，两位测试用户共用一个可见邮件池，不能证明真实用户独占邮箱。
3. 应分别看到 `Verified A` 和 `Verified B`。代理先移除三个客户端身份头，仅允许 Stargate 回填。检查页同时核对代理地址、唯一的用户 ID、精确邮箱和 `X-Auth-Email-Verified: true`，失败返回 403。记录运行时间、版本、运行时、访问路径及 A/B 结果。宿主转发与容器内访问应分开记录。

## 业务路径与恢复

- 将 `phorge/adapter-options.json` 用于独立测试 Phorge 的 Gorge 适配器。只允许该适配器，先在 Phorge 检查收件人和内容权限。将 `gorge/gorge.json` 作为 Gorge 的 `GORGE_MAILER_CONFIG_FILE`，将 `gorge/ca.pem` 单独挂载为 `SSL_CERT_FILE`。仅在私有网络使用 `gorge:7080`，禁止发布到宿主。唯一投递目标是 `owlmail:1465`，使用隐式 TLS 和系统账号，域为 `example.test`。测试证书有效期七天，不加入系统信任库。禁用其他适配器和外发回退。
- 等候单独评审的候选构建。挂载 `config/` 到 `/run/owlmail`（只读），`mail/` 到 `/data/mail`，`control/` 到 `/data/control`。确认非 root 服务用户能读取所需文件。身份命名空间为 `main`，策略为 `explicit-history`。业务 HTTP 只允许受信代理 `172.31.86.10/32` 访问。不得将测试检查页当成身份服务，或在正常构建中绕过门禁。详见[身份与历史归属约束](../../../docs/zh-CN/Stargate-Deployment.md)。
- 恢复前停止所有写入，确认队列已暂停。将邮件目录、控制库及 SQLite 日志、附件和身份映射作为一个一致快照放到 `backup/` 的新子目录，再保存一份独立受保护的副本。密钥、配置与上游持久卷单独安全保管。恢复到全新的隔离目录，核对文件清单、权限和版本，离线运行 `owlmail doctor -config /run/owlmail/owlmail.yaml`，再验证 A/B 归属和隔离。失败时保持停写，切回原快照。禁止混用两次生成的身份和控制库。
- 在本次 lab 目录执行 `docker compose down` 停止并保留卷。只在确认是可丢弃的新实验且无需恢复时执行 `docker compose --profile stage down --volumes`，随后安全移除本次私有目录。勿清理其他项目的卷。

[T02、T16、T17](../../../docs/en/Multiuser-Release-Readiness.md) 仍需独立的真实环境验收。配置和身份检查不覆盖真实用户邮箱所有权、历史归属、业务投递或候选制品恢复。
