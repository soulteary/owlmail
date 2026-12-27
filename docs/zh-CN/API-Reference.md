# OwlMail API 参考

本文档描述当前 OwlMail 源码实际注册的 HTTP 与 WebSocket API。新集成建议使用
带版本号的 `/api/v1` 路由。无版本路由继续服务已有 OwlMail 客户端和常见的
MailDev 风格工作流，但不代表与 MailDev 协议的逐项、逐字节一致。

**版本范围：**本页描述 OwlMail **0.17.0**，包含 Cursor 等待、测试运行选择器、邮件断言、投递历史与手动重试。原 `v0.10.1` 不包含这些新增能力；旧版用户参阅
[0.10.1 标签下的 API 参考](https://github.com/soulteary/owlmail/blob/v0.10.1/docs/zh-CN/API-Reference.md)。

从 [0.12.0](./Release-0.12.0.md) 起，邮件详情提供可选 `replyTo` 地址列表，保留原生
`Name` / `Address` 地址格式；MailDev 兼容接口使用 `name` / `address`。仅单个有效
`Reply-To` 邮件头产生该字段；缺省、格式错误或重复头不产生结构化值，原始 Headers
仍保留。`In-Reply-To` 继续表示被回复邮件的 Message-ID。此字段不加入列表摘要或搜索。
CID 附件引用支持 `src` 和 `href`，兼容部署子路径、编码引用与嵌套 MIME；未知或歧义
引用保持原值，旧附件文件名不改写。

## 基础地址与鉴权

默认基础地址为 `http://localhost:1080`。除 HTML、纯文本、附件、EML 和 ZIP
下载端点外，响应均为 JSON。

使用 `-web-user` / `OWLMAIL_WEB_USER` 与 `-web-password` /
`OWLMAIL_WEB_PASSWORD` 配置 HTTP Basic Auth。两项 Web 凭据都未配置时认证
关闭；只配置一项时按下表补全：

| 配置 | 实际凭据 |
|---|---|
| 两项都未设置 | 关闭鉴权 |
| 只设置用户名 | 使用该用户名，并生成一个 32 字符密码；密码只在 stderr 输出一次 |
| 只设置密码 | 使用默认用户名 `admin` 和已配置密码 |
| 两项都设置 | 使用已配置用户名和密码 |

自动生成的密码会在每次重启时变化；需要固定凭据时请显式配置两项。如果无法
将该密码写入 stderr，OwlMail 会启动失败，因为此时不存在可恢复的有效凭据。
健康检查端点不要求鉴权。离开可信本地开发环境时应同时启用 HTTPS。

```bash
curl -u admin:secret http://localhost:1080/api/v1/emails
```

### 浏览器来源校验

默认情况下，OwlMail 会校验请求中携带的 `Origin`，即使未启用 Basic Auth 也会校验。
本机浏览器能够访问回环监听端口，建议本地开发时也保持来源校验开启。

以下 `Origin` 会被放行：与请求自身来源一致的来源、监听端口自身的来源（配置的
Web 主机与 Web 端口上的回环名称，以及设置了 `-web-external-url` 时的该来源），
以及 `-web-allowed-origins` / `OWLMAIL_WEB_ALLOWED_ORIGINS` 中列出的来源。其余
一律在进入任何处理器之前返回纯文本 `403`，无需鉴权的健康检查端点同样如此。

不携带 `Origin` 的请求行为不变。`curl`、各语言 HTTP 库、CI 脚本与服务器之间的
调用通常省略该头，但客户端也可以显式发送，此时同样接受来源校验。

对显式列出的来源，响应中的 `Access-Control-Allow-Origin` 会精确回显该来源，并
附带 `Access-Control-Allow-Credentials: true`，预检返回 `204`，因此被允许的浏览器
客户端既能读取响应也能携带认证。所有响应都带 `Vary: Origin`。

`-web-allowed-origins '*'` 关闭该校验，恢复未认证部署过去提供的通配 CORS 策略；
它不能与具体来源同时出现，因此一个拼写错误不会悄悄放宽一份本应很窄的列表。在该
退出开关下，响应返回不可携带凭据的 `Access-Control-Allow-Origin: *`，而不是回显
调用方。

`/mcp` 使用独立的 `-mcp-allowed-origins` 列表。启用任意
[HTTP 扩展工具](./MCP-Reference.md#http-扩展工具配置)或配置 `-mcp-clients-file` 后，如果 Web 或 MCP 的来源列表
包含 `*`，OwlMail 会拒绝启动。

## OpenAPI 3.1 合约

版本控制中的规范合约提供
[JSON](../../openapi/openapi.json) 与 [YAML](../../openapi/openapi.yaml)
两种格式。运行中的服务也通过只读端点返回相同合约：

```bash
curl -u admin:secret http://localhost:1080/api/v1/openapi.json
curl -u admin:secret http://localhost:1080/api/v1/openapi.yaml
```

这两个合约端点遵循普通 Basic Auth 与浏览器来源策略。版本化 API 中只有
`/api/v1/health` 和 `/api/v1/ready` 公开。配置
`-base-pathname=/owlmail` 后，应访问
`/owlmail/api/v1/openapi.json`，返回值中的 `servers[0].url` 也会变为
`/owlmail/api/v1`。

合约只描述 OwlMail 原生 `/api/v1` 行为，明确排除无版本的 MailDev 风格兼容
路由。CI 会解析两种格式、验证二者语义一致、解析全部本地 `$ref`，并逐项
比较已注册的版本化方法/路径与合约，因此新增或删除 API 时会检测到合约漂移。

## 通用约定

- 默认邮件 ID 是八字符随机字符串；启用 `-use-uuid-for-email-id` 后，新邮件
  使用 UUID。两种格式均可查询。
- `GET /api/v1/emails/:id` 和 `GET /email/:id` **不会**自动标记已读；请显式
  调用对应的 `PATCH` 路由。
- 启用可选 MailDev REST facade 后，只有 `GET /api/email/:id` 会复现
  MailDev 的“读取即标记已读”副作用。
- 列表和预览端点默认 `limit=50`、`offset=0`，最大 `limit` 为 1000；非法值
  返回 `400`。
- 时间由 Go `time.Time` 编码为 RFC 3339 格式。
- 修改成功通常返回 `code`、`message` 和可选的 `data`；API 处理器产生的
  错误会返回对应 HTTP 状态码，以及 `code`、`error`、`message`。Basic
  Auth 与浏览器来源守卫会在进入 API 处理器前直接返回纯文本 `401` 或
  `403`。来源校验先于 Basic Auth 执行，因此 `403` 不表示鉴权已经成功。

列表响应示例：

```json
{
  "total": 1,
  "limit": 50,
  "offset": 0,
  "emails": [
    {
      "id": "aB3dEfGh",
      "time": "2026-08-29T12:00:00Z",
      "read": false,
      "subject": "Welcome",
      "from": [{ "Address": "sender@example.com", "Name": "Sender" }],
      "to": [{ "Address": "recipient@example.com", "Name": "" }]
    }
  ]
}
```

错误示例：

```json
{
  "code": "EMAIL_NOT_FOUND",
  "error": "EMAIL_NOT_FOUND",
  "message": "Email not found"
}
```

## 筛选、分页与导出

`GET /api/v1/emails`、`GET /email` 和两个预览路由支持：

| 查询参数 | 含义 |
|---|---|
| `limit` | 每页数量，默认 50，最大 1000 |
| `offset` | 跳过的匹配记录数，从 0 开始 |
| `q` | 在主题、纯文本和 HTML 中进行不区分大小写的子串搜索 |
| `from` | 在发件人地址或名称中进行不区分大小写的子串搜索 |
| `to` | 在收件人地址或名称中进行不区分大小写的子串搜索 |
| `dateFrom` | `YYYY-MM-DD` 格式的包含式起始日期 |
| `dateTo` | `YYYY-MM-DD` 格式的包含式结束日期 |
| `read` | `true` 或 `false` |
| `sortBy` | `time`、`subject`、`from`、`size` 或 `store`；省略时默认按时间倒序 |
| `sortOrder` | `asc` 或 `desc` |

格式错误、负数、超出范围或未知的查询值会返回 `400`，不再被静默替换为默认值。

导出路由支持相同筛选条件。设置 `ids=id1,id2` 时优先按给定 ID 导出。

精简预览中的 `preview` 字符串按 200 个 UTF-8 字节（而非字符）截断，发生截断时
追加 `...`。

## 版本化 API

### 邮件集合

| 方法与路径 | 用途 |
|---|---|
| `GET /api/v1/emails` | 分页返回完整邮件对象 |
| `GET /api/v1/emails/stats` | 返回总数、未读、已读及按日期统计 |
| `GET /api/v1/emails/preview` | 分页返回精简预览 |
| `GET /api/v1/emails/export` | 将匹配邮件作为 EML 文件打包为 ZIP 下载 |
| `DELETE /api/v1/emails` | 删除全部邮件 |
| `PATCH /api/v1/emails/read` | 全部标记为已读 |
| `DELETE /api/v1/emails/batch` | 按 JSON 请求体中的 ID 批量删除 |
| `PATCH /api/v1/emails/batch/read` | 按 JSON 请求体中的 ID 批量标记已读 |
| `POST /api/v1/emails/reload` | 从已配置邮件目录重新加载 EML |

两个批量路由都接收：

```json
{ "ids": ["aB3dEfGh", "550e8400-e29b-41d4-a716-446655440000"] }
```

每次批量请求最多接收 1000 个 ID；更大的请求会在修改邮箱前返回 `413`。

### 单封邮件

| 方法与路径 | 用途/响应类型 |
|---|---|
| `GET /api/v1/emails/:id` | 完整邮件 JSON |
| `DELETE /api/v1/emails/:id` | 删除单封邮件 |
| `PATCH /api/v1/emails/:id/read` | 标记单封邮件已读 |
| `GET /api/v1/emails/:id/html` | 清理后的 HTML，`text/html; charset=utf-8` |
| `GET /api/v1/emails/:id/source` | RFC 822 原始源码，`text/plain; charset=utf-8` |
| `GET /api/v1/emails/:id/raw` | 下载 EML，`message/rfc822` |
| `GET /api/v1/emails/:id/attachments/:filename` | 使用附件元数据 Content-Type 返回解码字节 |
| `GET /api/v1/emails/:id/actions/relay/preflight` | 在手动中继前预览经规则过滤的 SMTP envelope 收件人 |
| `POST /api/v1/emails/:id/actions/relay` | 按邮件原收件人中继 |
| `POST /api/v1/emails/:id/actions/relay/:relayTo` | 中继到一个明确地址 |
| `GET /api/v1/relay-jobs/:jobID` | 查询异步中继任务状态 |

原生 v1 中继路由要求先配置出站 SMTP，并返回 `202`、不透明任务 ID、跟随基础路径
的 `statusUrl` 和当前状态。轮询该地址直到状态变为 `succeeded` 或 `failed`。
失败任务只暴露受限的 `errorCategory`，不会返回下游原始错误。配置持久邮件目录后，
任务会在入队前原子写入 `.owlmail-meta/relay-jobs`，重启时会重新提交尚未完成的任务。
连接与超时错误使用指数退避和有界抖动，最多尝试三次；认证等已分类的永久错误立即
进入终态。任务响应会暴露尝试次数和下一次计划时间，但不包含下游原始错误。
完成记录会在 24 小时后过期。状态存储最多保存 1000 条；完成记录在完成后
至少保护一分钟，此后可能因容量压力提前淘汰，执行中任务永不淘汰。如果所有槽位都
在执行或仍处于保护期，新请求返回 `503` 和 `Retry-After: 1`。显式 `relayTo` 在
创建状态记录前限制为 1024 个 UTF-8 字节。持久化故障会使新中继请求返回 `503`，
不会静默接受易失任务。恢复语义为“至少一次”：若下游已接收但终态尚未落盘时崩溃，
重启后可能产生一次重复尝试。历史 `/email` 别名保持原响应行为；
可选 MailDev facade 最多等待 30 秒。

### 设置与系统

| 方法与路径 | 用途 |
|---|---|
| `GET /api/v1/settings` | 返回 SMTP、Web、出站、SMTP 鉴权和 TLS 运行时设置；不返回密钥 |
| `GET /api/v1/settings/outgoing` | 返回出站 SMTP 设置；不返回密码 |
| `PUT /api/v1/settings/outgoing` | 整体替换出站 SMTP 设置 |
| `PATCH /api/v1/settings/outgoing` | 更新部分出站 SMTP 字段 |
| `GET /api/v1/health` | 无需鉴权的存活检查 |
| `GET /api/v1/ready` | 无需鉴权、读取缓存的依赖 readiness 检查 |
| `GET /api/v1/version` | 构建/版本信息 |
| `GET /api/v1/ws` | 原生 WebSocket 端点 |
| `GET /api/v1/openapi.json` | 支持 base path 的 OpenAPI 3.1 JSON 合约 |
| `GET /api/v1/openapi.yaml` | 支持 base path 的 OpenAPI 3.1 YAML 合约 |

### 可选服务端点

以下端点只在对应功能启用时注册，并跟随配置的基础路径。指标端点遵循 Web Basic Auth 配置。
MCP 默认沿用 Web 认证。配置 [`-mcp-clients-file`](MCP-Reference.md#按客户端授权-http-mcp)
后，每次 MCP 请求都需要客户端的 Bearer 令牌，服务端会检查该客户端的工具清单。
Web 和 REST 仍使用各自原有的认证方式。

| 方法与路径 | 用途 |
|---|---|
| `GET /metrics` | 设置 `-metrics-enabled` 后提供 Prometheus 指标 |
| `GET /mcp` | 打开旧版 MCP 会话可选的独立 SSE 流 |
| `POST /mcp` | 发送现代无状态或旧版有状态 MCP JSON-RPC 消息 |
| `DELETE /mcp` | 终止旧版 MCP 会话 |

WebSocket upgrade header 或握手 key 格式错误时，会在建立 WebSocket 连接前返回
纯文本 `400`。

以下示例展示带标签的发布构建预期返回的版本来源字段。

```json
{
  "version": "0.17.0",
  "commit": "<完整 Git 提交 SHA>",
  "build_date": "<UTC RFC 3339 时间>",
  "branch": "v0.17.0",
  "go_version": "go1.27.5",
  "platform": "linux/amd64",
  "compiler": "gc"
}
```

发布二进制与容器镜像会在构建时注入前四项，并冒烟验证版本与提交。普通本地
`go build` 对未注入字段使用开发默认值。

出站设置请求体支持 `host`、`port`、`user`、`password`、`tlsMode`
（`plain`、强制 `starttls` 或隐式 `smtps`）、`insecureSkipVerify`、六个阶段
超时字段、`autoRelay`、`autoRelayAddr`、`allowRules`、`denyRules`。为兼容
MailDev，旧字段 `secure=true` 等同于 `smtps`。默认验证证书和主机名；
`insecureSkipVerify` 是显式的不安全退出选项。`plain` 模式拒绝凭据，
`starttls` 在扩展缺失或握手失败时不会降级。`host` 必填，`port` 必须在 1 到
65535 之间。API 修改仅保存在内存，不会改写进程参数或环境变量。PATCH 请求中的
规则列表如出现必须是数组；要清空列表请传空数组，`null` 不会触发更新。

NO AUTH 模式下，设置端点返回的 `smtpAuth` 为 `null`；启用强制认证后，该对象只
返回配置的用户名，不会返回密码。同时设置 `OWLMAIL_SMTP_USER` 与
`OWLMAIL_SMTP_PASSWORD` 后会强制执行 PLAIN/LOGIN 认证；只设置其中一项会启动
失败。设置 `OWLMAIL_SMTP_AUTH_REQUIRE_TLS=true` 后，AUTH 只能在 STARTTLS 后或
SMTPS 连接上执行，并要求启用 SMTP TLS；NO AUTH 模式下的匿名投递不受影响。该
启动策略不能通过设置 API 修改。详见
[运维与排障](./Operations.md#smtp-入口限制与鉴权模式)。

入站 DATA 处理默认限制为每进程 8 个并发事务，普通 SMTP、STARTTLS 与 SMTPS
共用上限。可通过 `OWLMAIL_SMTP_MAX_CONCURRENCY` 或 `-smtp-max-concurrency`
设置；`0` 表示不限制。达到上限时 SMTP 客户端收到可重试的 `451 4.3.2`，而不是
HTTP API 错误。该进程级启动配置不会由设置 API 返回或修改。

```bash
curl -u admin:secret \
  -H 'Content-Type: application/json' \
  -X PUT http://localhost:1080/api/v1/settings/outgoing \
  -d '{
    "host": "smtp.example.com",
    "port": 587,
    "user": "relay-user",
    "password": "relay-password",
    "tlsMode": "starttls",
    "connectTimeout": "10s",
    "tlsHandshakeTimeout": "10s",
    "authTimeout": "10s",
    "envelopeTimeout": "10s",
    "dataTimeout": "30s",
    "quitTimeout": "5s"
  }'
```

## 可选 MailDev REST facade

16 个 MailDev 3.0.1 兼容路由需显式启用。

```bash
owlmail -maildev-rest-compat
# 等价环境变量：
OWLMAIL_MAILDEV_REST_COMPAT=true owlmail
```

默认值为 `false`；关闭时以下路由返回 `404`。设置 `-base-pathname /owlmail`
后，它们位于 `/owlmail/api`。facade 复用 OwlMail 的监听端口、HTTPS、
CORS/来源保护和 Basic Auth；与 MailDev 一样，`/api/healthz` 无需认证。
实现直接委托给现有邮箱、持久化已读元数据、受保护删除、附件 Store 与出站 relay
worker，不创建第二套索引或存储格式。

| 方法和路径 | MailDev 兼容结果 |
|---|---|
| `GET /api/email` | 完整邮件 JSON 数组；支持 `skip`、可选 `limit`、可选 `sort=asc\|desc` 及字段/点路径过滤 |
| `GET /api/email/summary` | `{items,total,storeTotal,unread,skip,limit}`；默认 50、最大 200，并支持 `search`、`sort`、`unread=true` |
| `GET /api/email/:id` | MailDev 风格的详情。只有此路由会持久化未读→已读 |
| `DELETE /api/email/:id` | JSON 布尔值 `true`；ID 不存在返回 `404 {"error":"Email was not found"}` |
| `POST /api/email/delete` | 接收 `{"ids":[...]}`，返回 `{"deleted":[...],"notFound":[...]}` |
| `DELETE /api/email/all` | JSON 布尔值 `true` |
| `PATCH /api/email/read-all` | 实际变更的邮件数量 |
| `GET /api/email/:id/html` | HTML；将 CID 地址改写为兼容附件 URL |
| `GET /api/email/:id/source` | 原始 RFC 822 字节 |
| `GET /api/email/:id/download` | 名为 `<id>.eml` 的 `message/rfc822` 下载 |
| `GET /api/email/:id/attachment/:filename` | 按存储的媒体类型流式返回附件 |
| `POST /api/email/:id/relay` | 转发至原始收件人；尝试成功后返回 JSON 布尔值 `true` |
| `POST /api/email/:id/relay/:relayTo` | 转发至经过校验的显式收件地址 |
| `GET /api/config` | MailDev 形状的 `version`、`smtpPort`、`isOutgoingEnabled`、`outgoingHost` |
| `GET /api/healthz` | 公开的 JSON 布尔值 `true` |
| `GET /api/reloadMailsFromDirectory` | 重载已配置目录并返回 JSON 布尔值 `true` |

### 转发、重试与删除

两种转发 POST 最多等待 **30 秒**。HTTP 等待时限和出站 SMTP 超时分别计算。
等待结束后，已受理的任务仍会继续。即使返回 500，也应记录 `Location`（包含基础路径）
和 `X-OwlMail-Relay-Job-ID`，用 GET 查询该任务地址。

| HTTP | `X-OwlMail-Relay-Result` | 后续操作 |
|---|---|---|
| 200，JSON `true` | `succeeded` | 下游 SMTP 已接受 DATA，最终是否入箱仍需验证。 |
| 500 | `unconfirmed` | 等待超时或暂时无法确认状态。轮询原任务。 |
| 500 | `failed` | 任务已进入失败终态。核查尝试次数和下游日志，再决定是否重试。 |
| 500 | `already_pending` | 同一封邮件已有任务在处理。本次没有新建任务，也没有 `Location`。 |

同源浏览器和非浏览器客户端可直接读取这些响应头。OwlMail 的 CORS 策略没有向跨域脚本公开
`Location` 和上述自定义响应头。跨域调用、连接中断或响应头缺失时，请查 `GET /api/v1/relay-jobs?email_id=<id>` 和下游记录。
其他错误可能发生在受理之前，历史记录为空或已过期也不能证明未投递。
**不要自动重放原 POST。** 任务结束后再次提交相同请求可能重复投递。

后台任务遇到暂时性故障时最多尝试三次（含首次），SMTP 永久错误 5xx 会立即终止该任务。
若确认响应丢失，即使任务失败，下游也可能已接收。排除重复投递风险后，只有保留中的失败任务可用
`POST /api/v1/relay-jobs/:jobID/retry` 手动重试。要求原信仍在、配置有效，
沿用原收件人并返回**新任务**（202）。重试进行中或已成功的任务返回 409。详见[转发恢复](../en/Relay-Recovery.md)。

单封、批量、全部删除都可能返回 **409** 和 `X-OwlMail-Delete-Conflict: source_protected`。
旧版错误正文提示有转发任务，但原信正在读取或保护机制暂时不可用也可能阻止删除。
等原信解除保护后，先重新查询邮箱再重试。批量操作若在中途失败，前面的项目可能已经删除。
再次删除已不存在的单封邮件返回 404。删除不能取消转发。

兼容错误统一为单字段 `{"error":"..."}`。JSON、HTML、source、EML 与附件
保留各自 Content-Type。facade 不改变 `/api/v1` 的任何路由或 DTO。

此选项**只提供 REST 兼容**。OwlMail 不提供 Socket.IO 服务、namespace 握手、
polling transport，也不发送 MailDev 的 `newMail`、`deleteMail` 事件。
`/socket.io` 仍是 OwlMail 历史原生 RFC 6455 别名，不属于本 facade。

## 无版本兼容路由

这些路径沿用 MailDev 历史风格，供现有 OwlMail 集成继续使用。新代码应优先
使用 `/api/v1`。

| 方法与路径 | 版本化等价路径或用途 |
|---|---|
| `GET /email` | `GET /api/v1/emails` |
| `GET /email/:id` | `GET /api/v1/emails/:id` |
| `GET /email/:id/html` | `GET /api/v1/emails/:id/html` |
| `GET /email/:id/attachment/:filename` | `GET /api/v1/emails/:id/attachments/:filename` |
| `GET /email/:id/download` | `GET /api/v1/emails/:id/raw` |
| `GET /email/:id/source` | `GET /api/v1/emails/:id/source` |
| `DELETE /email/:id` | `DELETE /api/v1/emails/:id` |
| `DELETE /email/all` | `DELETE /api/v1/emails` |
| `PATCH /email/read-all` | `PATCH /api/v1/emails/read` |
| `PATCH /email/:id/read` | `PATCH /api/v1/emails/:id/read` |
| `POST /email/:id/relay` | `POST /api/v1/emails/:id/actions/relay` |
| `POST /email/:id/relay/:relayTo` | `POST /api/v1/emails/:id/actions/relay/:relayTo` |
| `GET /email/stats` | `GET /api/v1/emails/stats` |
| `GET /email/preview` | `GET /api/v1/emails/preview` |
| `POST /email/batch/delete` | 使用 `{ "ids": [...] }` 批量删除 |
| `POST /email/batch/read` | 使用 `{ "ids": [...] }` 批量标记已读 |
| `GET /email/export` | `GET /api/v1/emails/export` |
| `GET /socket.io` | 原生 WebSocket，**不是** Socket.IO 协议 |
| `GET /config` | `GET /api/v1/settings` |
| `GET /config/outgoing` | `GET /api/v1/settings/outgoing` |
| `PUT /config/outgoing` | `PUT /api/v1/settings/outgoing` |
| `PATCH /config/outgoing` | `PATCH /api/v1/settings/outgoing` |
| `GET /healthz` | `GET /api/v1/health` |
| `GET /readyz` | `GET /api/v1/ready` |
| `GET /reloadMailsFromDirectory` | 重新加载已配置邮件目录 |

## WebSocket 协议

两个 WebSocket 路径都实现标准 RFC 6455 WebSocket。浏览器不会对 WebSocket 施加
CORS，因此升级握手会执行上文同一套浏览器来源策略：携带不被允许的 `Origin` 的升级
会被拒绝，不携带 `Origin` 的升级照常接受。连接成功后先收到：

```json
{ "type": "connected", "message": "WebSocket connection established" }
```

服务端事件：

```json
{ "type": "new", "email": { "id": "aB3dEfGh", "subject": "Welcome" } }
```

```json
{ "type": "delete", "id": "aB3dEfGh" }
```

客户端可发送 `{ "type": "ping" }` 并收到 `{ "type": "pong" }`。这里没有
Socket.IO 帧、事件协商或降级传输。

## 可选 MailCatcher REST facade

设置 `-mailcatcher-rest-compat` 或 `OWLMAIL_MAILCATCHER_REST_COMPAT=true` 可启用
MailCatcher 风格的消息路由。该功能默认关闭，并遵循 OwlMail 的基础路径与 Web Basic
Auth 策略。

| 方法与路径 | 用途 |
|---|---|
| `GET /messages` | 列出消息元数据 |
| `DELETE /messages` | 删除全部消息 |
| `GET /messages/:id.json` | 返回消息元数据、格式与附件 |
| `GET /messages/:id.html` | 返回已重写 CID URL 的 HTML 正文 |
| `GET /messages/:id.plain` | 返回纯文本正文 |
| `GET /messages/:id.source` | 返回 RFC 822 源码 |
| `GET /messages/:id.eml` | 下载 RFC 822 邮件 |
| `GET /messages/:id/parts/*` | 使用通配内容 ID 路径返回附件或内联 MIME 部分 |
| `DELETE /messages/:id` | 删除单封消息 |

这是 REST 迁移辅助层，不模拟 MailCatcher 的 WebSocket 总线或整数 ID 分配；客户端应将
ID 视为不透明字符串。

## MailDev 迁移边界

MailDev 3.0.1 文档将 REST API 放在 `/api` 下，提供 `/api/email/summary` 和
`/api/email/delete`，读取详情时会标记已读，并使用 Socket.IO 事件。OwlMail 的
可选 REST facade 支持相同的 16 组方法和路径，[配对测试](Comparison-and-Migration.md)中有 10 组样本存在差异。请对照
[MailDev 官方 REST 参考](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/docs/rest.md)
和下表验证客户端，不要直接假设可以无缝替换。

| 范围 | MailDev 3.0.1 | OwlMail |
|---|---|---|
| API 前缀 | `/api`，还可配置基础路径 | 启用 facade 后相同；原生路由继续保留 |
| 列表结构 | MailDev 定义的邮件列表/摘要结构 | facade 结构相似，字段和时间格式有差异。原生 `/api/v1` 使用 OwlMail 信封结构 |
| 详情读取状态 | 获取详情即标记已读 | 仅 `/api/email/:id` 相同；原生详情无副作用 |
| 批量删除 | `POST /api/email/delete` | facade 使用相同方法和路径，原信受保护时可返回 409 |
| 实时协议 | Socket.IO，`newMail` / `deleteMail` | 原生 WebSocket，`new` / `delete` |
| 配置 | MailDev 3.0.1 CLI/配置项 | OwlMail 已文档化参数和受支持的 MailDev 环境变量别名 |

迁移自动化客户端前：

1. 用现有客户端验证 facade，或将新代码迁移到 `/api/v1`。
2. 如有需要，可继续使用 `MAILDEV_BASE_PATHNAME` 作为 OwlMail base path 别名。
3. 将 Socket.IO 客户端替换为原生 WebSocket 客户端；REST 开关不覆盖它。
4. 使用原生详情路由时，仍需显式标记已读。
5. 在预发布环境验证删除、中继、附件、鉴权和错误路径。

更完整的功能比较见
[功能、API 与迁移指南](./Comparison-and-Migration.md)。

## Cursor 等待与测试运行选择器

- `GET /api/v1/emails/cursor` 返回当前进程内已提交投递的 cursor。
- `POST /api/v1/emails/wait` 回放该 cursor 之后仍保留的邮件，并有界等待匹配投递。
- `DELETE /api/v1/test-runs/:runID/emails` 删除某次测试运行的有界快照，保留待处理的
  Relay 源邮件。

原生列表、预览与导出支持精确匹配的 `run_id` 和 `recipient` 查询选择器。发送邮件时
用 `X-OwlMail-Run-ID` 分组。这些选择器只组织测试数据，不提供认证或租户隔离。
Cursor 失效、超时结果、配额与清理语义见
[投递等待契约（English）](../en/Delivery-Waits-and-Test-Runs.md)。

## 确定性邮件断言

`POST /api/v1/emails/:id/check` 检查独立的邮件快照，不标记已读，也不请求 URL。
请求支持区分大小写的 `subject_contains` 和 `text_contains` 数组、精确的
`attachment_count`，以及按原始 `filename` 指定的附件期望；附件可附加
`content_type`、`sha256` 和 `max_bytes` 条件。重名附件会使对应断言失败，而不会
任意选择其中一个。

`allowed_link_hosts` 检查纯文本 URL、HTML 链接和图片中的 HTTP(S) 主机名，按完整
主机名匹配且忽略大小写。CID 与相对引用会出现在报告中，但不参与 HTTP(S) 主机名
检查。该功能是内容断言，不是安全扫描器；HTML 检查基于已保存的安全化内容。

`extract` 接受唯一名称、RE2 正则，以及 `text`（默认）、`subject` 或 `html` 类型的
`source`。有捕获组时返回第一组，否则返回完整匹配；没有匹配时返回空数组。

```json
{
  "subject_contains": ["Verify"],
  "text_contains": ["Your code"],
  "allowed_link_hosts": ["app.example.test"],
  "extract": [{"name": "code", "pattern": "code ([0-9]{6})"}]
}
```

HTTP 200 响应包含 `passed`、逐项 `checks`、`links` 与 `extractions`。断言失败时
`passed: false`；无效请求返回 400，过大请求返回 413，邮件不存在返回 404。
请求体上限为 64 KiB，组合选择器总数上限为 100，每份被检查的正文上限为 2 MiB。
链接数与每项提取的匹配数均最多 200，并带显式截断标志。提取值还共享 2 MiB 的
UTF-8 字节预算，用尽时设置 `extractions_truncated`。链接列表被截断会使允许主机名
断言失败；CI 若要求完整提取，也应把截断视为失败。

## 投递工作流

`GET /api/v1/relay-jobs` 与 `GET /api/v1/webhook-deliveries` 接受 `status`、精确
`email_id` 和 `limit`（1–1000，默认 100）。响应报告 `more_possible` 和
`persistence_healthy`，Webhook 还报告 `enabled`。Relay 任务包含 queued、succeeded
与 failed 状态。Webhook 历史保存最终结果、目标名、HTTP 状态、尝试次数与安全化的
错误分类，不包含 URL、凭据、载荷或原始错误。其上限为 1000 条、24 小时与 2 MiB
编码数据，超限时裁剪最旧记录；配置 spool 时保存到 `.owlmail-meta/webhook-history`。
清理邮箱不会删除工作流元数据。

`POST /api/v1/relay-jobs/:jobID/retry` 只从失败记录创建新的持久任务，并保留原来已
确认的收件人。源邮件必须仍存在；同一邮件有待处理 Relay 时拒绝并发重试。

`POST /api/v1/webhook-deliveries/:jobID/retry` 只重放仍在配置中的失败目标，沿用
原始 delivery ID，供接收方去重；成功目标不再发送。重放会以最新结果替换该投递的
最终摘要，并使用当前凭据与模板。源邮件必须仍存在。进程内同一投递的重放串行执行；
仅队列失败的任务通过现有队列恢复。入队失败仍可能留下可恢复的 outbox 工作，因此
投递语义仍是至少一次，接收方必须按 delivery ID 去重。

重放被接受返回 202；记录或源邮件不存在返回 404；记录不符合重试条件或已有待处理
重放返回 409；Webhook 队列或持久化服务关闭或不可用返回 503。历史持久化失败通过
`persistence_healthy: false` 暴露，不改变 SMTP 接受结果。历史是诊断元数据，不是
审计日志，也不保证恰好一次投递。损坏历史会被隔离，投递服务继续启动，恢复健康状态
保持失败直到一次干净的重启；删除时的 Relay 存储失败也会报告持久化不健康。
