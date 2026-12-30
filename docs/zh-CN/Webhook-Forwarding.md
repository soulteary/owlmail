# Webhook 消息转发

OwlMail 可以把符合规则的新邮件发送到一个或多个 HTTP 端点。该能力在服务端运行，不要求浏览器保持打开，也不会改变 MailDev 兼容 API。

## 在浏览器中生成或导入配置

打开 `http://localhost:1080/webhooks`，或点击收件箱中的 **Webhook 配置**，即可
生成版本 1 配置。内置中英文编辑器也支持通过文件选择、拖放或粘贴文本导入已有
JSON，按照文档中的目标限制进行校验，并复制或下载规范化结果。

编辑器只在本地工作：它不会上传配置，也不能修改正在运行的服务。下载 JSON 后，
请把文件放置或挂载到 OwlMail 可读位置，通过 `-webhook-config` 或
`OWLMAIL_WEBHOOK_CONFIG` 指定它，然后重启 OwlMail。类似
`${OWLMAIL_WEBHOOK_SECRET}` 的值会保留为占位符，必须在服务端启动环境中提供。

## 开启转发

最小有效配置只需要目标名称和 HTTP(S) 地址：

```json
{
  "version": 1,
  "targets": [
    {
      "name": "local-receiver",
      "url": "http://127.0.0.1:18080/owlmail"
    }
  ]
}
```

将配置保存为 `webhooks.json`。在本机端口 18080 启动[测试接收器](../../examples/webhooks/README.zh-CN.md)。
确认端口 1025 和 1080 空闲，再使用[本机二进制](../../README.zh-CN.md#使用二进制)和独立邮件目录启动服务。

```bash
./owlmail -mail-directory ./mail -webhook-config ./webhooks.json -webhook-max-concurrency 8
```

在 Docker 中，`127.0.0.1` 指向 OwlMail 容器自身。请使用同一网络中接收器的服务名，
并以只读方式挂载配置文件。参见 [Compose 示例](../../examples/webhooks/soulteary-webhook/README.zh-CN.md)。

本机运行时也可以在启动 OwlMail 前设置以下等价环境变量。

```bash
export OWLMAIL_MAIL_DIR=./mail
export OWLMAIL_WEBHOOK_CONFIG=./webhooks.json
export OWLMAIL_WEBHOOK_MAX_CONCURRENCY=8
```

如需在队列接收任务后仍能跨重启恢复，请使用持久邮件目录和开启持久化的 Redis 6.2 或更高版本。
以下示例要求 OwlMail 进程能解析主机名 `redis`。

```bash
export OWLMAIL_WEBHOOK_REDIS_URL=redis://redis:6379/0
export OWLMAIL_WEBHOOK_REDIS_PREFIX=owlmail:webhooks
export OWLMAIL_WEBHOOK_SHUTDOWN_TIMEOUT=15s
```

没有设置参数或环境变量时，Webhook 转发保持关闭。配置只在启动时校验一次；
修改文件后需要重启 OwlMail。

所有目标默认共用 8 个并发 HTTP 请求名额。仅当所有接收端可信、响应足够快且入口负载
可控时，才使用 `-webhook-max-concurrency 0`（或把环境变量设为 `0`）取消限制。

## 选择可运行示例

| 场景 | 配置 |
|---|---|
| 使用默认请求体转发所有新邮件 | [`examples/webhooks/minimal.json`](../../examples/webhooks/minimal.json) |
| 按收件人和主题过滤 | [`examples/webhooks/filtered-alerts.json`](../../examples/webhooks/filtered-alerts.json) |
| 带鉴权的自定义 JSON 和 HMAC | [`examples/webhooks/custom-json.json`](../../examples/webhooks/custom-json.json) |
| 全量归档与事故目标多路分发 | [`examples/webhooks/multiple-targets.json`](../../examples/webhooks/multiple-targets.json) |
| 纯文本请求体 | [`examples/webhooks/plain-text.json`](../../examples/webhooks/plain-text.json) |
| 完整 OwlMail + `soulteary/webhook` Compose 联动 | [`examples/webhooks/soulteary-webhook/`](../../examples/webhooks/soulteary-webhook/) |
| 单个目标展示大部分参数 | [`examples/webhooks.json`](../../examples/webhooks.json) |

[示例操作指南](../../examples/webhooks/README.zh-CN.md)包含仅监听本机的接收器、
完整启动命令和测试 SMTP 邮件。

## 配置格式

```json
{
  "version": 1,
  "targets": [
    {
      "name": "notifications",
      "url": "https://notify.example.com/hooks/owlmail",
      "method": "POST",
      "headers": {
        "Authorization": "Bearer ${OWLMAIL_WEBHOOK_TOKEN}"
      },
      "contentType": "application/json",
      "secret": "${OWLMAIL_WEBHOOK_SECRET}",
      "timeout": "5s",
      "retries": 2,
      "match": {
        "from": ["*@example.com"],
        "to": ["alerts@*"],
        "subject": ["*alert*", "*验证码*"],
        "text": ["*code*", "*验证码*"]
      },
      "bodyTemplate": "{\"title\":{{ json .Subject }},\"message\":{{ json .Text }}}"
    }
  ]
}
```

| 字段 | 必需 | 行为 |
|---|---:|---|
| `version` | 否 | 配置版本；省略或设置为 `1` 都表示版本 1。 |
| `targets` | 是 | 1～32 个目标，目标名称必须唯一。 |
| `name` | 是 | 仅用于日志的安全标识，最长 100 个 UTF-8 字节且不能包含换行；完整 URL 和配置密钥不会写入日志。 |
| `url` | 是 | 固定的 `http` 或 `https` 地址；拒绝用户信息和片段，不会跟随重定向。 |
| `method` | 否 | 默认 `POST`，支持 `POST`、`PUT`、`PATCH`。 |
| `headers` | 否 | 静态请求头；名称和值会被校验，不能覆盖 `Host` 和 `Content-Length`。 |
| `contentType` | 否 | 默认 `application/json`；显式 `Content-Type` 请求头优先。 |
| `secret` | 否 | 生成防重放的 `X-OwlMail-Signature-V2`，同时保留旧版仅正文签名。 |
| `timeout` | 否 | 每次请求的超时，默认 `5s`，最大 `1m`。 |
| `retries` | 否 | 0～5 次额外尝试；仅网络错误、408、425、429 和 5xx 会重试。 |
| `match` | 否 | 不区分大小写的通配符规则，语义见下文。 |
| `bodyTemplate` | 否 | 自定义请求体的 Go 文本模板；省略时发送默认事件结构。 |

`url`、请求头值和 `secret` 支持 `${VARIABLE}` 占位符。如果变量不存在或值为空，OwlMail 会在启动阶段报错，不会静默发送缺少鉴权信息的请求。

只有带花括号的 `${VARIABLE}` 会展开，`$VARIABLE` 会作为普通文本。环境变量
不会展开到 `name`、`contentType`、匹配规则或 `bodyTemplate`。

### 校验与限制

- 配置文件最大 1 MiB，只能包含一个 JSON 值，并拒绝未知字段；
- 版本 1 支持 1～32 个名称唯一的目标；
- 模板渲染后的请求体最大 2 MiB，超出时不会发出 HTTP 请求；
- 单次超时必须大于零且不超过一分钟，默认每次尝试五秒；
- `retries` 表示额外尝试次数，例如 `2` 表示最多请求三次；
- SMTP 和 Web 服务启动前，会先编译全部目标与模板，因此错误配置不会造成部分启用。

## 持久投递、死信与退出排空

每个已存储邮件事件都会先同步写入邮件目录下的 `.owlmail-webhook-outbox`，本地提交
完成后事件交接即返回。后台 worker 再把条目转交给 Redis 或内存队列，只有队列接收
成功才删除本地文件；队列临时失败时，outbox 条目会保留并重试。需要跨重启恢复时，
必须配置持久化的 `-mail-directory`，因为默认的进程专属临时目录不会被下个进程复用。

设置 `OWLMAIL_WEBHOOK_REDIS_URL` 后，consumer group worker 仅在所有匹配目标成功后
确认并删除 Stream 条目；进程崩溃遗留的 pending 条目会在 30 秒后被重新认领。目标
耗尽自身重试后，包含投递错误的记录会写入 `<prefix>:dead-letter`，随后移除活动条目。
Redis 必须在启动时可访问；启动后的 Redis 故障由本地 outbox 暂存，直到交接成功。

该语义是“至少一次”：若接收端已经成功、但进程在确认 Redis 前崩溃，重启后会
重复投递。接收端应使用稳定的 `X-OwlMail-Delivery-ID` 去重；仅使用邮件 ID 无法
区分同一邮件未来可能产生的多个事件。当前 consumer 配置面向每个前缀单个活动
OwlMail 实例。

退出时会先停止 SMTP 入口和新的队列交接，在 `-webhook-shutdown-timeout` 内排空
outbox、排队任务及执行中的投递，超时后再取消共享上下文。未配置 Redis 时，本地
文件只覆盖内存队列接收前的故障；条目转入内存队列后不再具备跨重启恢复能力。

## 并发与背压

`-webhook-max-concurrency` 限制所有邮件共享的并发目标 HTTP 请求数。默认值 `8`
适合本地开发和小型 CI 环境。估算初始值时，可以用“峰值每秒目标请求数 × 接收端
p95 响应秒数”，然后向上取整。

SMTP `DATA` 命令只等待本地 outbox 同步提交，不等待 Redis append、可用投递槽位或
目标 HTTP 请求。同一邮件命中的目标会独立调度，因此慢目标不会串行阻塞其他目标。

`0` 会保留旧版的无限并发行为，只应在明确需要无限制分发时使用；突发流量下可能
消耗大量内存和连接。

## 匹配规则

`from`、`to`、`subject`、`text` 支持 Go shell 风格通配符数组：`*`、`?`、
`[a-z]` 等字符组以及 `\` 转义。语法沿用 Go 的 `path.Match`，但过滤对象是任意文本
而非路径，因此 `*`、`?` 和字符组都可以匹配 `/`。

- 同一个字段内的多个规则是“或”关系；
- 多个非空字段之间是“且”关系；
- 空字段匹配所有邮件；
- 匹配不区分大小写；
- `to` 同时检查 SMTP 信封收件人，以及 To、Cc、Bcc 邮件头。
- `from` 同时检查解析后的 From 地址与 SMTP 信封发件人；
- `text` 只匹配解析后的纯文本正文，不搜索 HTML 或附件；只有 HTML 的邮件通常
  没有可匹配的 `text`；
- 不支持按任意邮件头过滤。如果接收端需要邮件头，可在自定义模板中读取 `.Headers`。

例如，下面的规则只转发来自 `example.com`、主题为告警或验证码、正文包含验证码的邮件：

```json
{
  "from": ["*@example.com"],
  "subject": ["*alert*", "*验证码*"],
  "text": ["*code*", "*验证码*"]
}
```

## 自定义请求体

模板可使用以下字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `.ID`、`.Subject`、`.Text`、`.HTML` | 字符串 | 邮件标识和内容。 |
| `.Time` | 时间 | 邮件头时间或接收时间。 |
| `.From`、`.To`、`.CC`、`.BCC` | 字符串数组 | 不带显示名称的解析后地址。 |
| `.EnvelopeFrom`、`.EnvelopeTo` | 字符串 / 字符串数组 | SMTP 信封地址。 |
| `.Size`、`.SizeHuman` | 数值 / 字符串 | 已保存邮件的大小。 |
| `.Attachments`、`.AttachmentCount` | 数组 / 数值 | 安全的附件元数据；不暴露附件正文和本地路径。 |
| `.Headers` | 映射 | 解析后的邮件头，仅在显式模板中可用。 |

模板函数：

- `json VALUE`：把值安全编码为 JSON，避免引号或换行破坏请求结构；
- `join STRINGS SEPARATOR`：连接地址数组；
- `truncate STRING LENGTH`：按 Unicode 字符数截断文本。

模板使用 `missingkey=error`；映射键不存在或模板执行错误会使该目标发送失败。
解析后的地址只包含邮箱地址，不包含显示名称。`.Headers` 的值可能是字符串、数组
或其他解析类型，因此应通过 `json` 传递，不要假设所有值都是字符串。

使用 `json` 转义邮件内容。将以下配置保存为 `webhooks.json` 并重启服务后，
OwlMail 会向本机接收器发送主题和纯文本正文的前 4000 个 Unicode 码点。

```json
{
  "version": 1,
  "targets": [
    {
      "name": "local-receiver",
      "url": "http://127.0.0.1:18080/owlmail",
      "bodyTemplate": "{\"title\":{{ json .Subject }},\"message\":{{ json (truncate .Text 4000) }}}"
    }
  ]
}
```

未配置模板时，默认发送：

```json
{
  "event": "email.received",
  "message": "示例\n邮件正文",
  "email": {
    "id": "email-id",
    "time": "2026-08-29T12:00:00Z",
    "subject": "示例",
    "from": ["sender@example.com"],
    "to": ["recipient@example.com"],
    "envelopeFrom": "sender@example.com",
    "envelopeTo": ["recipient@example.com"],
    "text": "邮件正文",
    "html": "<p>邮件正文</p>",
    "size": 123,
    "sizeHuman": "123 B",
    "attachments": [
      {
        "fileName": "report.txt",
        "contentType": "text/plain",
        "size": 42
      }
    ],
    "attachmentCount": 1
  }
}
```

`cc`、`bcc`、`html`、信封字段和 `attachments` 等可选值为空时会省略。
默认请求体有意不包含 `headers`，只有显式模板可以读取。附件正文和本地存储路径
永远不会发送。

## 请求头

| 请求头 | 值 |
|---|---|
| `Content-Type` | 目标的 `contentType`，默认为 `application/json`；显式自定义请求头优先。 |
| `User-Agent` | 默认为 `OwlMail-Webhook/1`，可用自定义请求头覆盖。 |
| `X-OwlMail-Event` | 固定为 `email.received`。 |
| `X-OwlMail-Email-ID` | OwlMail 邮件 ID。 |
| `X-OwlMail-Delivery-ID` | 稳定的队列任务 ID，接收端应以此作为幂等键。 |
| `X-OwlMail-Timestamp` | 配置 `secret` 时发送的 UTC RFC 3339 签名时间。 |
| `X-OwlMail-Nonce` | 每次 HTTP 尝试使用的新随机值。 |
| `X-OwlMail-Signature-V2` | `v2=` 加上对 `timestamp + "." + nonce + "." + 原始请求体` 计算的 HMAC-SHA256。接收端应要求此头、限制时间窗口并拒绝重复 nonce。 |
| `X-OwlMail-Signature` | 为兼容旧接收端保留的仅正文签名，不具备防重放能力。 |

重试使用相同请求体和 delivery ID，但每次生成新的时间戳与 nonce。

## 发送到 `soulteary/webhook`

[Compose 示例](../../examples/webhooks/soulteary-webhook/compose.yaml)固定使用
`ghcr.io/soulteary/owlmail:0.17.1` 和 `soulteary/webhook:runner-7.3.4`。
先停止上文启动的本机进程，或用 `docker stop owlmail` 停止快速开始中的容器，
释放端口 `1025` 和 `1080`，确认 `9000` 也空闲。示例使用绑定挂载，容器引擎需要能读取示例目录。
准备好 Bash、OpenSSL 和 Docker Compose，在仓库根目录执行以下命令。

```bash
cd examples/webhooks/soulteary-webhook &&
export OWLMAIL_WEBHOOK_SECRET="$(openssl rand -hex 32)" &&
test -n "$OWLMAIL_WEBHOOK_SECRET" &&
docker compose up
```

保持 Compose 运行，在第二个终端按[完整联动指南](../../examples/webhooks/soulteary-webhook/README.zh-CN.md)
检查 `/readyz`、发送测试邮件并查看结果。本例先通过 `X-OwlMail-Signature` 校验原始请求体，
再把 JSON 字段传给 `print-email.sh`。该兼容签名仅覆盖请求体，不能防止重放。

手动部署时，请把下方 URL 换成 [`soulteary/webhook`](https://github.com/soulteary/webhook)
提供的 Hook 地址。示例中的主机名 `webhook` 假定两个容器位于同一网络。

```json
{
  "version": 1,
  "targets": [
    {
      "name": "automation",
      "url": "http://webhook:9000/hooks/owlmail",
      "secret": "${OWLMAIL_WEBHOOK_SECRET}",
      "bodyTemplate": "{\"message\":{{ json .Text }},\"title\":{{ json .Subject }},\"emailId\":{{ json .ID }}}"
    }
  ]
}
```

对应的 `soulteary/webhook` Hook 配置如下。这是 Go 模板源文件，在
`soulteary/webhook -template` 渲染之前有意不是合法 JSON：

```text
[
  {
    "id": "owlmail",
    "execute-command": "/app/notify.sh",
    "incoming-payload-content-type": "application/json",
    "http-methods": ["POST"],
    "pass-environment-to-command": [
      { "source": "payload", "name": "message", "envname": "OWLMAIL_MESSAGE" },
      { "source": "payload", "name": "title", "envname": "OWLMAIL_TITLE" },
      { "source": "payload", "name": "emailId", "envname": "OWLMAIL_EMAIL_ID" }
    ],
    "trigger-rule": {
      "match": {
        "type": "payload-hmac-sha256",
        "secret": "{{ getenv "OWLMAIL_WEBHOOK_SECRET" | js }}",
        "parameter": { "source": "header", "name": "X-OwlMail-Signature" }
      }
    }
  }
]
```

Hook 文件使用 `getenv` 时，需要用 `-template` 参数启动 `soulteary/webhook`。
两个容器应配置相同的 `OWLMAIL_WEBHOOK_SECRET`。

## 发送生命周期与问题排查

1. OwlMail 先解析并保存 SMTP 邮件；
2. SMTP 确认前，`new` 事件会同步写入本地 outbox。HTTP 投递仍是异步的，因此目标
   缓慢或失败不会改变已保存邮件和最终的 SMTP 接收结果；HTTP 并发耗尽也不会阻塞
   outbox 交接；
3. 命中的目标独立调度，进程级上限按每个目标 HTTP 请求获取；
4. 2xx 表示目标完成。网络错误、408、425、429 和 5xx 会根据需要等待约
   100 ms、200 ms、400 ms、800 ms、1.6 s 后重试；不会解析 `Retry-After`；
5. 其他 3xx/4xx 会立即失败，响应正文不会参与处理。

Redis 模式提供持久化投递队列、重启恢复与死信 Stream。未配置 Redis 时，本地
outbox 仅持久化到内存队列接收任务为止；重试耗尽的任务会记录错误，重启后不会
重放。关闭时会在配置的期限内排空已接收任务，详见
[关闭与投递保证](./Operations.md#关闭与投递保证)。

本地检查时，可在不同终端运行内置接收器和最小配置：

```bash
go run ./examples/webhooks/receiver
go run ./cmd/owlmail -webhook-config ./examples/webhooks/minimal.json
```

排查建议：

- 启动错误通常来自非法 JSON、未知字段、缺失 `${VARIABLE}`、错误通配符/时长
  或模板解析失败；
- 没有收到请求通常表示规则未命中，可暂时移除 `match` 或改用 `minimal.json`；
- 容器内的 `127.0.0.1` 指向 OwlMail 自身，应使用接收器服务名和容器端口；
- HTTP 401/403 通常表示自定义 Token 或 HMAC 密钥不同。HMAC 覆盖请求体的精确
  字节，验证前不要重新格式化请求体；
- 成功发送记录在 verbose 日志中；失败日志包含安全目标名、状态和尝试次数，
  不包含完整 URL 或密钥。

## 运行与安全边界

- Webhook 目标会收到邮件内容，只能配置可信目的地；
- 容器私网之外优先使用 HTTPS，并使用 HMAC 签名；
- 配置文件建议设置为 `0600`，Token 和密钥通过环境变量传入；
- 任意 2xx 都视为成功；重定向和其他非 2xx 响应视为失败；
- Webhook 发送相对于 SMTP 存储是异步的，发送失败不会拒收或删除邮件；
- 重试可能造成重复请求，执行非幂等动作前应使用 `X-OwlMail-Delivery-ID` 去重；
  邮件 ID 不是唯一的投递标识。
- 默认请求体可能同时包含纯文本和 HTML 正文；接收端只需要标题或验证码时，
  应使用自定义模板减少数据；
- Webhook 转发是“至少一次”而非“恰好一次”；需要跨重启恢复时，应使用 Redis
  与支持幂等处理的持久化下游服务。
