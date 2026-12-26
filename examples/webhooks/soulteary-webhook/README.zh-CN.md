# OwlMail 0.16.0 + `soulteary/webhook:runner-7.3.4`

向 OwlMail 发送一封测试邮件，观察 [WebHook](https://github.com/soulteary/webhook)
如何校验 HMAC-SHA256 签名、将 JSON 字段映射为环境变量并执行 `print-email.sh`。
脚本只打印摘要，不会转发邮件。

[Compose](compose.yaml) 固定使用 `ghcr.io/soulteary/owlmail:0.16.0` 和
`soulteary/webhook:runner-7.3.4`。`runner` 镜像提供脚本需要的 `/bin/sh` 和健康检查
需要的 BusyBox `wget`。请确保 UID/GID 65532 能读取挂载的模板和脚本，并能执行脚本。

## 终端一：启动服务

请准备 Docker Compose、Bash、OpenSSL 和支持 SMTP 的 curl 7.71 或更高版本。
先释放宿主机端口 `1025`（SMTP）和 `1080`（Web 界面），确认 `9000`（WebHook）也空闲。
如果[快速开始](../../../README.zh-CN.md)中的容器仍在运行，先执行 `docker stop owlmail`。
若本机 OwlMail 进程占用这些端口，也请先停止该进程。

在仓库根目录执行以下命令，让 Compose 保持在前台运行。

```bash
cd examples/webhooks/soulteary-webhook &&
export OWLMAIL_WEBHOOK_SECRET="$(openssl rand -hex 32)" &&
test -n "$OWLMAIL_WEBHOOK_SECRET" &&
docker compose up
```

两个容器共用新生成的随机密钥。`compose.yaml` 中的备用密钥是公开的，仅供本地演示使用。
Compose 会等 WebHook 的 `/health` 检查通过后再启动 OwlMail。三个端口在宿主机上均仅绑定
`127.0.0.1`。本例开启了 `DEBUG` 和 `VERBOSE`，日志可能包含邮件内容，请只使用合成测试数据。

如果 WebHook 读取 `/app/hooks.json.tmpl` 时报告 `operation not permitted`，
请检查容器引擎是否能读取宿主机上的示例目录。在原目录执行 `docker compose down`，
将 `compose.yaml`、`hooks.json.tmpl`、`print-email.sh` 和 `owlmail.json` 一起复制到
已与容器引擎共享的目录，保留脚本的执行权限。进入新目录，从 `export` 那一行开始重新执行启动命令。

## 终端二：发送测试邮件

在第二个终端检查 OwlMail 是否就绪。

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 2 \
  --retry 10 --retry-all-errors --retry-delay 1 \
  --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:1080/readyz
```

看到 `HTTP 200` 后，再发送一封测试邮件。

```bash
curl --url smtp://127.0.0.1:1025 --noproxy '*' --crlf --max-time 10 \
  --mail-from monitor@example.test \
  --mail-rcpt ops@example.test \
  --upload-file - <<'MAIL'
From: monitor@example.test
To: ops@example.test
Subject: Demo alert
Content-Type: text/plain; charset=utf-8

The integration works.
MAIL
```

打开[收件箱](http://127.0.0.1:1080)，查看主题为 **Demo alert** 的邮件。
在终端一的 `webhook` 服务日志中确认 Hook 已触发。脚本会打印 `event: email.received`、
`title: Demo alert` 和 `message: The integration works.`。
[配置编辑器](http://127.0.0.1:1080/webhooks) 可导入和校验 `owlmail.json`。
修改配置文件后需重启 OwlMail 才能生效。

## 停止和清理

回到终端一按 Ctrl+C，在示例目录中执行以下命令。

```bash
docker compose down
unset OWLMAIL_WEBHOOK_SECRET
```

示例没有配置持久邮件卷，移除容器后测试邮件也会丢失。如果之前停止了快速开始中的容器，
请执行 `docker start owlmail` 并再次检查 `/readyz`。

## 投递流程

- [`owlmail.json`](owlmail.json) 指定 Compose 网络中的目标地址 `http://webhook:9000/hooks/owlmail`。
  OwlMail 通过 POST 发送 JSON，每次请求超时为 5 秒。遇到网络错误或 HTTP 408、425、429、5xx
  响应时，最多重试两次。实际接收端应使用 `X-OwlMail-Delivery-ID` 去重。
- [`hooks.json.tmpl`](hooks.json.tmpl) 在执行 [`print-email.sh`](print-email.sh) 前，
  会用 `X-OwlMail-Signature` 校验原始请求体。如果脚本未执行，请检查两端密钥是否一致、请求体
  是否被修改。该兼容签名仅覆盖请求体，不能防止重放。新接收端应校验 `X-OwlMail-Signature-V2`，
  拒绝过期时间戳和重复使用的 nonce。
- `OWLMAIL_WEBHOOK_MAX_CONCURRENCY=8` 将所有目标的并发 HTTP 请求总数限制为 8。
  只有接收端能承受无限并发时才设为 `0`。

## 不使用容器运行

在隔离的测试主机上停止 Compose 服务，打开两个终端，均进入 `examples/webhooks/soulteary-webhook`
目录。通过安全方式在两个终端的环境变量 `OWLMAIL_WEBHOOK_SECRET` 中设置相同的随机密钥。
确认两个可执行文件都在 `PATH` 中，然后在第一个终端启动 WebHook。

```bash
export OWLMAIL_WEBHOOK_COMMAND="$PWD/print-email.sh"
export OWLMAIL_WEBHOOK_WORKDIR="$PWD"
webhook -template -hooks hooks.json.tmpl -verbose -debug
```

在第二个终端启动 OwlMail。另开第三个终端，按前面的步骤检查就绪状态并发送测试邮件。

```bash
export OWLMAIL_WEBHOOK_URL='http://127.0.0.1:9000/hooks/owlmail'
export OWLMAIL_WEBHOOK_MAX_CONCURRENCY=8
owlmail -webhook-config owlmail.json
```

## 升级与回滚

先停止原有服务，保留共享密钥、字段映射和回环地址绑定。如果挂载了 `/app/mail` 邮件卷，
请在停机时完整备份。OwlMail 0.16.0 沿用 0.15.5 的存储格式，应用回滚时恢复旧版镜像
或可执行文件即可。详见 [0.16.0 升级兼容性和回滚](../../../docs/zh-CN/Release-0.16.0.md#升级兼容性和回滚)。

带身份验证的 HTTP 反向代理可以保护 Web 界面，但不能保护 SMTP。请将 1025 端口绑定到可信接口，
或通过网络策略、防火墙或私有隧道隔离。实际部署时请启用 Web Basic Auth，关闭调试日志，
限制可执行命令路径和执行时间。

[English](README.md) ·
[Webhook 消息转发参考](../../../docs/zh-CN/Webhook-Forwarding.md) ·
[WebHook 侧联动指南](https://github.com/soulteary/webhook/blob/main/docs/zh-CN/OwlMail-Integration.md)
