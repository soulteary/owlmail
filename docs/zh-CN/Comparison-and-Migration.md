# OwlMail × MailDev × MailCatcher × Mailpit 功能、API 与迁移指南

如果每个 Node 测试进程都要自行启动和关闭邮箱，可以用 [MailDev 的 Node API](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/docs/api.md#L115-L164)。
多个并行任务共用收件箱时，[OwlMail 的游标和运行标识](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Delivery-Waits-and-Test-Runs.md)
能让任务只等待和清理自己的邮件。Ruby 项目可用 [MailCatcher](https://github.com/sj26/mailcatcher/blob/43e488e2a5692532c131a87d5bd16a973ee8db56/README.md) 的 `catchmail`。
需要 POP3、标签和 HTML 兼容性检查时，可考虑 [Mailpit](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/README.md)。

## 源码基线

日期表示源码复核时间。本次更新对照 [OwlMail 发布版](https://github.com/soulteary/owlmail/releases/tag/v0.15.6) 与 [MailDev 发布版](https://github.com/maildev/maildev/releases/tag/maildev%403.0.1)。
另外两个项目沿用 9 月的独立审查结果。链接指向[基线清单](../comparison-baselines.json)中的固定提交。

- [OwlMail 0.15.6](https://github.com/soulteary/owlmail/tree/2701dd8c19bf2771d33e14cdb8fc15f62b465beb) · 2026-12-26
- [MailDev 3.0.1](https://github.com/maildev/maildev/tree/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a) · 2026-12-26
- [MailCatcher main 0.11.0](https://github.com/sj26/mailcatcher/tree/43e488e2a5692532c131a87d5bd16a973ee8db56) · 2026-09-03
- [Mailpit v1.31.1 + 3](https://github.com/axllent/mailpit/tree/0bbbb233db56b185035ec3d1730228506dbb8f04) · 2026-09-12

**发布后的修复。** MailDev 在 `main` 的 [1be8e7f](https://github.com/maildev/maildev/commit/1be8e7f7c5c49c6324e3505aeedf66636a7aa500) 中修复了 CLI 读取
`MAILDEV_INCOMING_CERT` 和 `MAILDEV_INCOMING_KEY` 的问题。
[3.0.1 的环境变量映射](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/cli/src/config/env.ts) 缺少这两项。使用该版本时请显式传入 `--incoming-cert` 和 `--incoming-key`。

**历史快照。** MailCatcher 当时的[源码版本](https://github.com/sj26/mailcatcher/blob/43e488e2a5692532c131a87d5bd16a973ee8db56/lib/mail_catcher/version.rb)为 0.11.0，旧版指南将同一提交误标为 0.11.2。
该快照领先于 [v0.10.0](https://github.com/sj26/mailcatcher/releases/tag/v0.10.0)。
Mailpit 的审查提交在 [v1.31.1](https://github.com/axllent/mailpit/tree/17a70ba7a87dc96c04646a59493389ec17af5cfb)
之后，多出 `56d501b`、`39351ee` 和 `0bbbb23` 三个提交。结论仅适用于这些快照。本次未做同负载性能测试。

## 功能对比

| 能力 | OwlMail 0.15.6 | MailDev 3.0.1 | MailCatcher main 0.11.0 | Mailpit v1.31.1 + 3 |
|---|---|---|---|---|
| 运行时 | 单个 Go 可执行文件内嵌 Web 资源 | Node.js（20.x 需 20.19+，22.x 需 22.12+，或 ≥24）、TypeScript 和 React | Ruby 3.3+、EventMachine/Sinatra | Go 单二进制，内嵌 Vue 3 与 Bootstrap 5 资源 |
| 常用场景 | 按测试批次等待、断言与清理 | Node 进程内测试和浏览器检查 | 极简 Ruby/sendmail 工作流 | 单个二进制内的邮件检查与校验功能广度 |
| 配置 | 扁平 YAML/JSON 文件、环境变量别名和 CLI | JS/TS 或 JSON 文件、环境变量和 CLI | 命令行配置 | CLI 参数与 `MP_*` 环境变量。只有 relay、转发和标签规则使用 YAML 文件 |
| SMTP 收信 | 可在主端口启用 STARTTLS，另开 SMTPS 端口 | 默认明文，可在监听端口启用隐式 TLS | 简单 SMTP Server | SMTP，可选 STARTTLS、强制 STARTTLS 模式与强制 SSL/TLS 模式 |
| 邮件大小 | 默认 100 MiB，按 MiB 配置 | 默认 50 MiB，按字节配置 | 未记录等价控制 | `--max-message-size` 可配置，默认 50 MiB（flag 帮助写作 MB，代码按 1024×1024 换算），`0` 表示不限制，同时限制 `/api/v1/send` 请求体 |
| DATA 并发 | 每进程默认 8，设为 0 表示不限 | 未见对应的进程级 DATA 限流说明 | 未记录等价限流 | 被审查源码中未发现进程级限流。`--smtp-max-recipients` 将单封收件人数限制为 100 |
| 持久化 | EML 原子提交、恢复、异常文件隔离和可选 SQLite 索引 | 可配置 EML 和附件目录，启动时恢复 | SQLite 内存数据库 | 单个 SQLite 数据库保存 zstd 压缩后的原始邮件。未设置 `--database` 时使用退出即删除的临时文件 |
| 保留策略 | 按天数、封数、本地磁盘用量 | `--max-emails` 限制封数 | 最大消息数量 | 按邮件数量（默认 500）和邮件时间。没有本地磁盘占用上限 |
| 附件 | 解码文件存本地或 S3 | 本地文件 | 随内存消息数据库保存 | 从已保存的原始邮件按需解析，并提供图片缩略图路由。没有远程对象存储 |
| REST API | `/api/v1`、历史路由和可选兼容接口 | `/api` | `/messages` | `/api/v1` 路由，附带生成的 `swagger.json` 与内嵌 Swagger UI。没有 MailDev 或 MailCatcher facade |
| 实时更新 | 标准 WebSocket，地址为 `/api/v1/ws` | Socket.IO | WebSocket，浏览器可退化为轮询 | 原生 RFC 6455 WebSocket，位于 `/api/events` |
| 界面 | 多宽度预览、Verify、Deliveries 与 ZIP 导出 | React 多宽度预览、邮件头与原文 | 简单 HTML/纯文本/源码视图及键盘导航 | Vue/Bootstrap 界面，含搜索过滤、标签、深色主题、移动端预览、HTML 兼容性、链接与 SpamAssassin 检查以及 HTML 截图。被审查源码中未发现多语言层 |
| MCP | 7 个只读工具，可等待收信 | 5 个工具，可删除单封和下载附件 | 无内置 MCP | 无内置 MCP |
| Webhook | 过滤、模板、HMAC、重试、本地待发记录和可选 Redis Streams | 应用自行订阅 Node 或 Socket.IO 事件 | 无内置通用 Webhook | 单个 `--webhook-url` 在新邮件到达时收到一次 JSON POST，带限速和可选延迟。没有过滤、签名、重试或持久 outbox |
| 转发 | 手动和自动转发共用可恢复任务 | 手动和自动 SMTP 转发 | 无可比的出站中继流程 | 通过 `POST /api/v1/message/{ID}/release` 同步投递，支持收件人允许与阻止正则，另有自动中继和独立的转发配置 |
| sendmail 替代 | `owlmail sendmail` | 未见内置等价命令 | `catchmail` | `mailpit sendmail`，以及同一代码树构建的独立 sendmail 二进制 |
| 运维 | 存活和就绪检查、可选 Prometheus 指标、JSON 日志 | 健康端点和应用日志 | 基础应用日志 | `livez` 与 `readyz` 端点、可等待就绪的 `mailpit readyz` 命令，以及可挂在 Web 监听器或独立端口上的 Prometheus 指标 |
| 嵌入能力 | Go 包位于 `internal/` | 公开 Node API | 主要作为独立 Ruby 命令 | 无文档化嵌入接口。存储、SMTP 和 POP3 都位于 `internal/` |
| 路径前缀 | Web、API、WebSocket 与 MCP 均可配置 | 支持自定义前缀 | 通过 http-path 支持 | 通过 `--webroot` 支持 |
| 鉴权 | Web Basic Auth 和 SMTP AUTH，可要求 AUTH 使用 TLS | Web 和入站 SMTP 凭据 | 面向可信开发环境 | Web/API、SMTP、POP3 与 Send API 各自使用独立 htpasswd 文件。可选 UI TLS。提供接受任意 SMTP 凭据的模式 |
| 多实例共享邮箱 | 每个邮件目录只允许一个可写进程 | 未记录共享邮箱支持 | 不支持 | `--tenant-id` 为所有表加前缀，数据库值为 `http(s)` 时使用 rqlite 驱动打开，因此多实例可共享同一数据库。并发写入行为未在此验证 |

运行要求、限制与常用功能的依据见 [OwlMail 架构](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Architecture.md)、
[配置](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/config/config.go)、[运维指南](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Operations.md)、
[MailDev CLI 版本要求](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/cli/package.json#L48-L50)、[默认值](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/cli/src/config/defaults.ts)、
[MailDev 用法](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/README.md)、[MailCatcher 包配置](https://github.com/sj26/mailcatcher/blob/43e488e2a5692532c131a87d5bd16a973ee8db56/mailcatcher.gemspec)、
[Mailpit 参数](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/cmd/root.go) 和[默认值](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/config/config.go)。

### 邮件检查与存储

- [OwlMail Verify](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Email-Verification-UI.md) 可检查主题和纯文本子串、HTTP(S) 链接的主机名，
  **不会访问链接**。[REST 断言](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/emailcheck/check.go#L28-L98) 还可检查附件数量、文件名、
  类型、大小上限和 SHA-256，并用正则提取字段。[Mailpit](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/README.md) 提供 HTML 兼容性评分、
  链接检查、可选 SpamAssassin 评分、POP3、标签、SMTP Chaos 和 JSON 发信接口。
  OwlMail 的[故障接收器](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Fault-Injection.md) 是独立测试程序，用来模拟出站 Relay 和 Webhook 失败。
- MailDev 和 OwlMail 的宿主机 CLI 默认都使用临时存储。需要重启恢复时，请分别指定独立邮件目录。
  [MailDev](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/cli/src/server/orchestrator.ts#L116-L142) 在启动时恢复已存邮件。
  [OwlMail](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Operations.md#L61-L119) 先提交附件，再以 EML 的原子重命名标记提交完成，恢复时隔离损坏文件。
  SQLite 只做可重建的索引。即使启用 S3，原信、元数据和投递状态仍需在本地保存。迁移先备份并用副本验证，
  禁止两个服务共写同一目录。
- [MailCatcher](https://github.com/sj26/mailcatcher/blob/43e488e2a5692532c131a87d5bd16a973ee8db56/lib/mail_catcher/mail.rb#L11) 将邮件保存在内存里。[Mailpit](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/config/config.go)
  未指定 `--database` 时使用临时数据库。原审查只核对了租户前缀和 rqlite 配置，未实测并发写入。
- [OwlMail 发布版](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/config/mode.go#L71-L81) 拒绝启动 `multiuser`。运行标识只在可信收件箱中筛选邮件，
  不能隔离用户权限。本文描述单机版 0.15.6，可选 MCP 写操作和多人访问不在该版本范围内。

### 浏览器与网络配置

[Mailpit 的 `--allowed-hosts`](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/server/cors.go) 对经过中间件的请求检查 `Host`，
[探针路由](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/server/server.go#L75-L76) 除外。
[OwlMail 的 Web 策略](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_web_origin.go#L56-L135) 将浏览器的 `Origin`
与请求自身来源、监听来源和 `-web-allowed-origins` 比较。
[MCP](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_mcp_origin.go) 另有独立的 `-mcp-allowed-origins`。
客户端可以省略 `Origin`。共用实例应限制网络访问并配置身份认证。

## API 与实时事件

| 工作流 | MailDev | OwlMail | MailCatcher | Mailpit |
|---|---|---|---|---|
| 列表 | `GET /api/email` | `GET /api/v1/emails` | `GET /messages` | `GET /api/v1/messages` |
| 摘要 | `GET /api/email/summary` | `GET /api/v1/emails/preview` | 未记录摘要 API | 列表已包含摘要 |
| 详情 | `GET /api/email/:id` 标记已读 | `GET /api/v1/emails/:id` 不改变已读状态 | `GET /messages/:id.json` | `GET /api/v1/message/{ID}` 标记已读，支持 `latest` |
| HTML 和原文 | `/api/email/:id/html` 和 `/source` 后缀 | `/api/v1/emails/:id/html` 和 `/source` 后缀 | `/messages/:id.html`、`.plain`、`.source` | `/view/{ID}.html` 和 `/api/v1/message/{ID}/raw` |
| 附件 | `/api/email/:id/attachment/:filename` | `/api/v1/emails/:id/attachments/:filename` | `/messages/:id/parts/:cid` | `/api/v1/message/{ID}/part/{PartID}` |
| 实时事件 | Socket.IO | `/api/v1/ws` WebSocket | WebSocket 或轮询 | `/api/events` WebSocket |
| 进程内嵌入 | Node `MailDev` 类 | 无公开 Go API | 独立服务 | 独立服务 |

表中列的是原生路径，见 [MailDev REST](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/docs/rest.md)、[OwlMail 路由](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api.go#L359-L421)、
[MailCatcher](https://github.com/sj26/mailcatcher/blob/43e488e2a5692532c131a87d5bd16a973ee8db56/lib/mail_catcher/web/application.rb#L54-L153) 和 [Mailpit 路由](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/server/server.go)。
OwlMail 可选的 [MailCatcher 兼容接口](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_mailcatcher_compat.go)
只支持部分 `/messages` 路由，实时事件需单独适配。
**OwlMail 没有 Mailpit 兼容层。** 两者原生 REST 前缀均为 `/api/v1`，但邮件、附件和事件路径都需要改写。

### 从 MailDev 迁移

使用空的临时收件箱。在一个终端启动[已发布的镜像](https://github.com/soulteary/owlmail/releases/tag/v0.15.6)，另开终端查询两组接口。

```sh
docker run --rm -p 127.0.0.1:1025:1025 -p 127.0.0.1:1080:1080 \
  -e OWLMAIL_MAILDEV_REST_COMPAT=true ghcr.io/soulteary/owlmail:0.15.6
```

```sh
curl --fail http://127.0.0.1:1080/api/email/summary
curl --fail http://127.0.0.1:1080/api/v1/emails/preview
```

**16 组方法和路径均已实测。** 静态路由覆盖按
[MailDev 注册代码](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/api/src/server.ts#L260-L605)
和 [OwlMail 兼容路由](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_maildev_compat.go#L21-L43)
统计，有无指定转发地址分列，排除 MCP、实时事件、静态资源及框架自动注册的方法。
兼容层须显式设置 `-maildev-rest-compat` 或上述环境变量。未开启时 16 组请求均返回 404。

2026-12-26 的[双服务对照测试](../../tests/compat/maildev/README.md)中，**6 组样本一致，10 组存在差异**。
实测列比较 MailDev 与 OwlMail 兼容接口对同一输入的响应和副作用，既包括时间格式等细节，
也包括转发时能否删除等行为。原生接口列供迁移参考。详见[脱敏响应基线](../../tests/compat/maildev/expected.json)。

| MailDev 与 OwlMail 兼容接口 | OwlMail 原生接口 | 样本实测 | 迁移检查 |
|---|---|---|---|
| `GET /api/email` | `GET /api/v1/emails` | 已知差异 | 默认完整数组变为分页对象，使用 `offset` 替代 `skip`，默认每页 50 封 |
| `GET /api/email/summary` | `GET /api/v1/emails/preview` | 已知差异 | 从 `items` 换为 `previews`，搜索和排序参数也不同 |
| `GET /api/email/:id` | `GET /api/v1/emails/:id` | 已知差异 | 兼容接口自动标已读，原生接口需显式调用 `PATCH /api/v1/emails/:id/read` |
| `GET /api/email/:id/html` | `GET /api/v1/emails/:id/html` | 已知差异 | 核对内联图片和附件引用 |
| `GET /api/email/:id/source` | `GET /api/v1/emails/:id/source` | 已知差异 | 获取原文 |
| `GET /api/email/:id/download` | `GET /api/v1/emails/:id/raw` | 一致 | 下载 EML |
| `GET /api/email/:id/attachment/:filename` | `GET /api/v1/emails/:id/attachments/:filename` | 一致 | 注意 attachment 的单复数，使用生成的文件名，验证重名附件 |
| `DELETE /api/email/:id` | `DELETE /api/v1/emails/:id` | 已知差异 | OwlMail 会保护待转发源邮件，删除可返回 409 |
| `POST /api/email/delete` | `DELETE /api/v1/emails/batch` | 一致 | 批删的方法及结果字段变化 |
| `DELETE /api/email/all` | `DELETE /api/v1/emails` | 一致 | 共用实例优先按运行标识清理 |
| `PATCH /api/email/read-all` | `PATCH /api/v1/emails/read` | 一致 | 计数的返回结构不同 |
| `POST /api/email/:id/relay` | `POST /api/v1/emails/:id/actions/relay` | 已知差异 | 原生接口返回 202，需继续查任务 |
| `POST /api/email/:id/relay/:relayTo` | `POST /api/v1/emails/:id/actions/relay/:relayTo` | 已知差异 | 显式指定收件人，同样是异步任务 |
| `GET /api/config` | `GET /api/v1/settings` | 已知差异 | 字段集合不同 |
| `GET /api/healthz` | `GET /api/v1/health` | 一致 | 原生另有 `/api/v1/ready` 检查就绪状态 |
| `GET /api/reloadMailsFromDirectory` | `POST /api/v1/emails/reload` | 已知差异 | 方法由 GET 变为 POST |

原文和下载的 EML 都与输入逐字节一致。原文接口在 MailDev 中没有 Content-Type，OwlMail 返回
`application/octet-stream`。HTML 中的 CID 图片在 MailDev 中变为 data URL，OwlMail 则返回附件路径。
使用自定义 SMTP 端口时，MailDev 配置接口仍报 1025，OwlMail 返回实际监听端口。
导入无元数据的 EML 后，MailDev 标为已读，OwlMail 标为未读，重启后仍有该差异。

两种转发请求中，本机接收器都将 DATA 确认推迟了 32 秒。MailDev 等待确认后返回成功。
OwlMail 兼容接口先超时返回 500，随后任务成功。转发期间尝试删除原信，MailDev 返回 200，
OwlMail 返回 409。指定转发收件人后，MailDev 在当前进程内把 `to` 改为转发地址，OwlMail 保留原值。
详见[逐项结果](../../tests/compat/maildev/README.md#observed-differences)。

[MailDev](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/api/src/server.ts#L625-L654) 通过 Socket.IO 推送 `newMail` 摘要和 `deleteMail`，
[首次读详情](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/api/src/server.ts#L347-L367) 还会推送 `readMail`。
[OwlMail WebSocket](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/API-Reference.md#L436-L468) 使用 JSON 的 `type` 表示 `new` 或 `delete`。
历史别名 [`/socket.io`](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api.go#L537-L538) 仍使用标准 WebSocket。
Socket.IO 客户端和 Node 进程内接口需要分别改写。

### 并行测试与 Agent

两条流水线发送的邮件主题和收件人相同时，只取最新一封可能取到另一个任务的邮件。
使用 MailDev 时可[为每个测试进程启动独立实例](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/docs/api.md#L115-L164)，由系统分配端口，
在触发业务前监听 `new`。OwlMail 也支持[动态端口](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Operations.md#L916-L930)。
共用测试实例时可使用[按运行批次筛选的接口](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Delivery-Waits-and-Test-Runs.md)。

1. 用 `GET /api/v1/emails/cursor` 保存游标，然后触发业务邮件，附上唯一的 `X-OwlMail-Run-ID`。
2. 调用 `POST /api/v1/emails/wait`，传入 `after`、`run_id` 和精确匹配信封收件人的 `recipient`。
   HTTP 200 仍可能返回 `timed_out: true`。进程重启后游标失效。
3. 调用 `POST /api/v1/emails/:id/check` 并检查 `passed`。
4. 使用 `DELETE /api/v1/test-runs/:runID/emails` 清理，检查 `failed` 和 `more_possible`。
   [双批次回归测试](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_delivery_wait_test.go#L18-L61) 验证清理当前批次后，另一个批次仍然可读。

MailDev 和 OwlMail 均支持可选的 Streamable HTTP 和 stdio MCP。切换时需要调整客户端的工具名、参数和权限。

- [MailDev 工具](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/mcp/src/handlers.ts#L223-L325) 包括 `maildev_search_emails`、
  `maildev_get_email`、`maildev_get_latest_email`、`maildev_delete_email` 和 `maildev_get_attachment`。
  [stdio 进程](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/mcp/src/server.ts#L38-L53) 调用 REST。
  [`monitor-email-delivery`](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/docs/mcp.md#L203-L211) 是提示词。
- [OwlMail MCP](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/MCP-Reference.md) 默认关闭。HTTP 与 Web 共用监听器，路径为
  `<base-pathname>/mcp`。`owlmail mcp-stdio -mail-directory DIR` 扫描已提交的 EML 文件。
  两种传输都提供 `list_emails`、`search_emails`、`get_email`、`get_email_source`、
  `list_attachments`、`get_latest_email` 和 `wait_for_email`。原始 MIME 中可能包含编码后的附件。
  0.15.6 没有专用的解码附件下载、删除、标记已读或转发工具。清理操作请使用 REST。

**0.16.0 新增能力，未计入 0.15.6 对比。** OwlMail 单机 HTTP 的[工具清单](MCP-Reference.md)可按需增加
`get_attachment`、`check_email`、`mark_email_read` 和 `delete_email`。迁移 MailDev 客户端时，
请按生成文件名下载附件并核对摘要。先展示删除预览，确认邮件 ID 后再传 `dry_run: false`。
默认七项和目录 stdio 保持只读，按测试批次清理仍走 REST。

### 配置与外发

[已映射变量](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/config/config.go#L68-L146) 的优先级从高到低依次为 CLI 参数、
`MAILDEV_*`、`OWLMAIL_*`、配置文件、默认值。迁移后应删除重复的旧变量。

| MailDev CLI | OwlMail | 检查项 |
|---|---|---|
| SMTP `[::]:1025`，Web `0.0.0.0:1080` | 宿主机端口相同，均监听 `localhost` | [容器](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/Dockerfile#L68-L80) 使用 `0.0.0.0` 和 `/app/mail`，持久化需挂卷。 |
| `--incoming-secure` | `-tls` 与 `-smtps-port` | MailDev 在监听端口使用隐式 TLS。OwlMail 在主端口开启 STARTTLS，并在 465 提供 SMTPS。`-smtps-port 0` 可关闭第二个监听器。 |
| `MAILDEV_MAX_MESSAGE_SIZE=52428800` | `OWLMAIL_SMTP_MAX_MESSAGE_MB=50` | 字节换成正整数 MiB。 |
| `MAILDEV_MAX_EMAILS=1000` | `OWLMAIL_MAIL_MAX_MESSAGES=1000` | 导入前核对保留策略。 |
| `MAILDEV_MCP=true` | `OWLMAIL_MCP_ENABLED=true` | 启用后路径默认为 `/mcp`，需调整工具调用。 |
| `MAILDEV_AUTO_RELAY=qa@example.test` | `OWLMAIL_AUTO_RELAY=true` 加 `OWLMAIL_AUTO_RELAY_ADDR=qa@example.test` | 拆分开关与地址。 |
| 默认 25 端口，上游支持时升级 STARTTLS | 默认 587 端口，模式为 `plain` | 显式设置 `OWLMAIL_OUTGOING_PORT` 与 `OWLMAIL_OUTGOING_TLS_MODE`。使用凭据时须选 `starttls` 或 `smtps`。清除旧的 `MAILDEV_OUTGOING_SECURE`。 |

见 [MailDev SMTP](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/smtp/src/server.ts#L520-L558)、[出站默认值](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/cli/src/server/orchestrator.ts#L300-L341)、
[STARTTLS](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/README.md#L177-L185)、[OwlMail 监听配置](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Operations.md#L654-L662)、
[出站配置优先级](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/config/config.go#L208-L228) 和[凭据校验](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/outgoing/smtp.go#L47-L92)。

**启用转发前先复核实际收件人。** 开启自动转发、使用原始信封收件人且未指定统一转发地址时，
[MailDev](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/smtp/src/relay.ts#L272-L297) 按文件顺序取最后命中的规则，未匹配时默认允许。
OwlMail [加载时将规则分组](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/cmd/owlmail/main.go#L1396-L1429)，并按[先 deny、后 allow 的顺序处理](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/outgoing/outgoing.go#L228-L296)。
有允许列表时，未命中默认拒绝。下表结果已由[本机 SMTP 接收器](../../tests/compat/maildev/expected.json)记录。每组额外发送一封双方都允许的邮件，确认接收器可用。

| 文件中的规则顺序 | 信封收件人 | MailDev | OwlMail |
|---|---|---|---|
| 先 `allow *`，再 `deny *@example.test` | `qa@example.test` | 拒绝 | 允许 |
| 仅 `allow qa@example.test` | `other@example.test` | 允许 | 拒绝 |

[MailDev](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/smtp/src/server.ts#L791-L808) 等自动转发尝试结束后才发出 `new`。
[OwlMail](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Relay-Recovery.md) 记录转发意图并在后台执行。原生接口返回 202 和任务地址。
[兼容接口](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_maildev_compat.go#L303-L324) 最长等待同一任务 30 秒，
成功时返回 `true`。重试前先查任务状态。恢复后可能重复投递，上游 SMTP 接收也不能证明最终入箱。

[Webhook 投递](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Webhook-Forwarding.md#L145-L166) 有独立的重试策略。
需要跨重启恢复时，使用持久邮件目录和开启持久化的 Redis Streams，并按 `X-OwlMail-Delivery-ID` 去重。
仅靠本地待发记录无法恢复所有已交给内存队列的事件。
