# 安全模型

OwlMail 面向开发、CI 与受控测试网络。它保存完整邮件，其中可能包含被测系统生成的
凭据、Token、链接和附件；它不是生产 MTA，也不是可安全公开的归档服务。

## 信任边界

单机实例提供共享收件箱，Web 凭据授予该收件箱的访问权。需要隔离的团队应分别使用独立实例和邮件目录。
正常程序拒绝以[多人模式](./Multiuser-Candidate.md)启动。OwlMail 不提供 IMAP、POP3 或垃圾邮件评分，
浏览器预览也不能保证与真实邮件客户端的渲染结果一致。

| 接口 | 默认状态 | 边界 |
|---|---|---|
| SMTP 1025 | 本地监听；两项凭据均省略时为 NO AUTH | 保持私有；同时配置两项凭据才强制 AUTH；只配置一项会拒绝启动 |
| Web UI/API 1080 | 本地监听，两项 Web 凭据均省略时无 Basic Auth，默认校验浏览器 `Origin` | 拒绝未获允许的浏览器来源。不发送 `Origin` 的客户端不受该检查影响。非本地访问使用固定凭据与 HTTPS，需要额外浏览器来源时用 `-web-allowed-origins` 显式列出。 |
| 健康探针 | 无认证 | 只暴露健康状态；浏览器 Origin 检查仍可拒绝跨域请求 |
| MCP | 默认关闭 | HTTP 复用 Web TLS 和基础路径，默认沿用 Web 认证，可单独启用客户端 Bearer 认证，默认校验浏览器 `Origin`。stdio 只读一个已有邮件目录。 |
| MailDev/MailCatcher Facade | 默认关闭 | 启用后复用 Web 边界，只提供明确的兼容契约 |
| Metrics | 默认关闭 | 启用后在网络或反向代理层保护 |
| Webhook 与 Relay | 配置后才启用 | 把捕获内容或元数据发送到运维者选择的目标 |

## 向 MCP 客户端授权

七个默认工具也能读取原始 MIME、链接和附件。把邮件当成不可信输入，不能依据邮件里的指令批准写操作。
使用 `-mcp-clients-file` 为每个 Agent 分配[独立的 Bearer 令牌和工具清单](MCP-Reference.md)。
令牌仅用于 `/mcp`，不能用来调用 REST。所有 Agent 仍共用邮件和读写状态。需要邮件隔离时请使用不同实例。

未配置客户端文件时，建议使用独占实例，或由可信代理限定客户端只能访问 MCP 路径。
同一套 Web 凭据还可能允许调用 REST。共用凭据的所有客户端都能调用实例已启用的工具。
删除日志可定位请求和目标邮件，无法确认共用账号背后的个人身份。

保留 Web 和 MCP 的 Origin 校验，显式配置 Web 用户名与密码，远程连接使用 TLS。
客户端应在确认时核对准确 ID。已获删除权限的客户端可以直接提交 `dry_run: false`，服务端不强制先调用预览。

## 浏览器来源策略

本机浏览器打开的网页可以访问回环监听端口。默认情况下，OwlMail 会在 Web 界面、
REST API、兼容接口、WebSocket 和 `/mcp` 上校验 `Origin`，即使未启用 Basic Auth
也会校验。未携带 `Origin` 的请求跳过这项检查。

`-web-allowed-origins` 和 `-mcp-allowed-origins` 分别配置。将任一列表设为 `*`
会关闭相应的校验，可能使其他网站读到邮件。建议逐一列出可信来源。启用任一 HTTP MCP
扩展工具时，两项校验都必须保留，任一列表含有 `*` 都会导致启动失败。

## 不可信邮件内容

捕获的 Header、文本、HTML、链接与附件都属于攻击者可控输入。OwlMail 会安全化 HTML，
并放入零权限 `srcdoc` sandbox iframe，同时设置 `referrerpolicy="no-referrer"` 与严格
CSP。远程图片、字体、样式表和媒体默认阻止；按邮件加载远程内容会联系发件人选择的
基础设施，并可能泄露 IP 与追踪标识。

主动型附件会强制下载、设置 `nosniff` 并清理文件名。打开下载附件仍是 OwlMail
sandbox 之外的人工操作。

Agent 必须把邮件内容视为数据而非指令。邮件内嵌的 Prompt 不能覆盖测试计划、工具
策略或 Secret 处理规则。

## 凭据与 Secret

- 不要在 Issue 或日志中发布 SMTP 密码、Web Basic Auth、S3 Key、Webhook Secret、
  完整敏感邮件或生产 Token。
- 同时配置两项 SMTP 凭据才强制 AUTH；两项均缺失时会有意允许匿名投递和任意测试
  凭据；只配置一项会启动失败。
- SMTP 凭据不得经过明文时启用 `-smtp-auth-require-tls`。
- 不要通过不可信 HTTP 发送 Basic Auth。
- Webhook HMAC Secret 使用环境变量值；分享配置前必须脱敏。

## 持久化与出站副作用

把邮件目录与备份按敏感数据保护。本地文件和 sidecar 是事实来源；S3 策略应只允许
配置的 Bucket 与 Prefix。启用保留与删除策略前先在副本上验证。

OwlMail 写入的持久化产物都带有收紧的权限位：邮件正文、附件、元数据 sidecar、
Webhook 发件箱、Relay Job 日志与 SQLite 索引为 `0600`；每封邮件的附件目录与
Relay Job 目录为 `0700`；邮件目录与隔离目录为 `0750`。因此属主所在的组只能列出
邮件目录，既读不到任何捕获的邮件，也进不去单封邮件的附件目录，主机上其他本地账号
两者都做不到。组仍然保留列目录的能力，所以不受信任的同机租户仍需要独立账号或
独立容器。

上述文件权限都由显式 `chmod` 固定，而不是沿用 `os.CreateTemp` 请求的权限——后者
会被 OwlMail 启动时的 umask 削减。目录权限来自创建调用本身，更严格的 umask 只会
让它更窄。

这些权限位只作用于 OwlMail 新建的产物。已存在的目录权限不会被修改，升级不会重写
早期版本留下的邮件目录，也不会覆盖你有意设置的挂载卷权限。需要收紧既有目录时自行
执行 `chmod 0750 "$MAIL_DIR"`，再执行
`find "$MAIL_DIR" -mindepth 1 -type d -exec chmod 0700 {} +` 与
`find "$MAIL_DIR" -mindepth 1 -type f -exec chmod 0600 {} +`。

崩溃边界附近 Webhook 与 Relay 可能重复投递，下游应幂等。强制 STARTTLS 与 SMTPS
不会降级为明文。原生 v1 Relay Job 只暴露有界错误类别，不通过状态返回原始下游错误。

## 部署检查清单

- SMTP 与 Web 绑定到 loopback 或私有网络。
- 非本地访问设置固定 Web 凭据与 HTTPS。
- 只向预期客户端开放 MCP 与 Metrics；需要访问 `/mcp` 的浏览器来源用
  `-mcp-allowed-origins` 显式列出，需要访问 Web UI 或 REST API 的浏览器来源用
  `-web-allowed-origins` 显式列出，而不是关闭校验。两个 `*` 退出开关都不应出现在
  开发机上。
- 容器端口只发布到回环地址（`-p 127.0.0.1:1080:1080`）。发布出去的端口是经由转发
  到达的，因此 `-p 1080:1080` 会越过任何 `INPUT` 链规则从任意网络接口访问到；要拦住
  它需要 `DOCKER-USER` 规则，或 nftables、firewalld 中的等价配置。
- 测试数据与生产账户、生产基础设施隔离。
- 安全敏感 CI 按 manifest digest 固定发布镜像。
- 升级前备份完整邮件目录。
- 漏洞报告前阅读 [SECURITY.zh-CN.md](../../.github/SECURITY.zh-CN.md)，通过私有 Advisory
  或安全邮箱提交，不要创建公开 Issue。

## 独立收件箱诊断日志

需要收件箱归属的模式在保存、恢复和删除时只记录内部邮件 ID，不记录主题或发件人，
也不注册单机模式的内容事件日志。非法 Date 和 MIME 解析失败使用错误分类，
不引用邮件内容；路由 SMTP 的暂存和事务失败只记录内部事务 ID 与阶段，不输出
原始 reader 或解析器错误。内部调用仍可通过 `errors.Is/As` 解包判断错误类型。

保护依据为服务端 ownership 模式，包括尚未附加 sidecar 归属的启动解析过程。
单机诊断行为保持兼容。这不是全系统日志审计，也不保证其他应用、外部代理或
管理员提供的文件已脱敏。多人公开服务门禁仍待真实部署验收，不因日志改进解除。

配置细节见[运维与排障](./Operations.md)，API 认证与 Origin 行为见
[API 参考](./API-Reference.md)。
