# MCP 参考

OwlMail **0.17.1** 通过兼容两个协议时代的 Streamable HTTP 与 `owlmail mcp-stdio`
默认提供七个只读工具。

从 [0.12.0](./Release-0.12.0.md) 起，邮件详情提供可选 `reply_to` 地址列表，用于表示有效
`Reply-To` 的回复目标。缺省、格式错误或重复头时省略；HTTP 和只读 stdio 目录恢复
使用同一解析规则。列表摘要、搜索条件和工具写入权限保持原有契约。

## Transport

| 模式 | 启用或启动 | 端点与行为 |
|---|---|---|
| HTTP | `-mcp-enabled` 或 `OWLMAIL_MCP_ENABLED=true` | `/mcp` 或 `<base-pathname>/mcp`；新旧客户端默认复用 Web 认证，也可按客户端使用独立的 Bearer 令牌 |
| stdio | `owlmail mcp-stdio -mail-directory DIR` | 从已有目录读取已提交 EML；协议走 stdout，日志走 stderr |

## 按客户端授权 HTTP MCP

通过 `-mcp-clients-file PATH`、`OWLMAIL_MCP_CLIENTS_FILE` 或平面配置键 `mcp-clients-file` 为每个 Agent 设置独立的 Bearer 令牌和工具清单。未配置文件时，HTTP MCP 沿用 Web 认证设置和全实例工具清单，Web 密码也可能授予 REST 权限。

**所有客户端仍共享单机邮箱和进程级等待配额。** 获准的工具可以处理邮箱里的任意邮件。`recipient` 与 `run_id` 仅用于筛选。需要隔离邮件数据时，请使用独立实例。即使关闭 `get_attachment`，`get_email_source` 仍可能返回附件内容。

### 在同一测试实例中配置两个 Agent

以下示例让 `watch` 查看摘要和等待投递。将邮件 ID 交给 `review` 后，它可以查看详情并标记已读。两个客户端都不能删除邮件。在可信的管理机上运行一次下面的命令创建私有目录，目录已存在时脚本会停止。

```sh
python3 - <<'PY'
import hashlib, json, os, secrets
from pathlib import Path

os.umask(0o077)
folder = Path.home() / ".owlmail-clients"
folder.mkdir(mode=0o700)
clients = []
for name, tools in [
    ("watch", ["list_emails", "wait_for_email"]),
    ("review", ["get_email", "mark_email_read"]),
]:
    token = "omcp_" + secrets.token_hex(32)
    (folder / f"{name}.token").write_text(token, encoding="ascii")
    digest = hashlib.sha256(token.encode("ascii")).hexdigest()
    clients.append({"id": name, "token_sha256": digest, "tools": tools})
(folder / "clients.json").write_text(json.dumps({"clients": clients}), encoding="utf-8")
PY
```

将两份令牌分别存入对应客户端的密钥存储，每个 Agent 只能访问自己的令牌。服务端只需要 `clients.json` 及独立的 Web 凭据。请勿把令牌写入提示词、代码仓库或日志。先在服务环境中设置 `OWLMAIL_WEB_PASSWORD`，停止之前使用 `./mail` 的实例，再运行以下命令。

```sh
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail -mcp-extra-tools mark_email_read -mcp-clients-file "$HOME/.owlmail-clients/clients.json"
```

配置客户端在 MCP 的每个 `POST`、`GET` 和 `DELETE` 请求中发送 `Authorization: Bearer <token>`。远程连接请使用 HTTPS。通过 Origin 校验后，缺少令牌、令牌错误或使用 Web Basic Auth 都会收到 `401`。Web 和 REST 沿用自身的认证方式。两个协议版本都按令牌选择工具清单，旧版会话也按客户端分别存放。客户端自报的 `clientInfo` 不参与授权。

### 策略文件校验规则

- 启用 standalone 模式、`-mcp-enabled` 和 Web 监听，显式指定 Web 用户名与密码，同时保留 Web、MCP 的 Origin 校验。文件不可读或内容无效时，启动和 `doctor` 检查都会失败。
- 使用不超过 64 KiB 的普通 UTF-8 JSON 文件，顶层只含 `clients` 数组，包含 1 至 64 个对象。对象字段限 `id`、`token_sha256` 和 `tools`，名称区分大小写，禁止重复键。
- `id` 必须唯一，匹配 `[A-Za-z0-9][A-Za-z0-9_.-]{0,63}`。成功标记已读和删除操作的日志会记录此标识，请勿使用敏感信息。
- 每个客户端独立生成 32 字节随机值，编码为 64 个小写十六进制字符，加上前缀 `omcp_` 作为令牌。对**含前缀、不带换行的全部 69 个 ASCII 字符**计算 SHA-256，将小写十六进制摘要存入 `token_sha256`。重复摘要会被拒绝。启用客户端文件后，Web 密码不能使用 MCP 令牌格式。
- `tools` 是非空数组，须逐项列出获准工具，包括只读工具。未知名称、重复项和通配符都会导致校验失败。扩展工具还须通过 `-mcp-extra-tools` 启用。工具发现和直接调用都受这份清单限制。
- 轮换令牌时替换摘要，撤销时删除对应条目。使用相同配置运行 `doctor`，通过后重启。若要撤销最后一位客户端，请一并关闭 HTTP MCP 并移除策略和扩展配置。单独移除文件选项会恢复共享 Web 认证。

| 获准工具 | 一并开放的资源与提示词 |
|---|---|
| `list_emails` | `owlmail://inbox` 与 `owlmail://stats` |
| `get_email` | `owlmail://email/{id}` |
| `wait_for_email` | `wait_for_delivery` |
| `wait_for_email` 和 `get_email` | `registration_verification_email` 与 `password_reset_email` |

## HTTP 扩展工具配置

OwlMail 0.17.1 可独立启用四个扩展工具。`get_attachment` 和 `check_email` 只读，`mark_email_read` 和 `delete_email` 可修改邮箱。通过 `-mcp-extra-tools` 参数选择。列表默认为空，关闭所有扩展工具。

先在服务环境中设置 `OWLMAIL_WEB_PASSWORD`，再用固定用户名运行程序。先停止之前的实例，再从同一工作目录启动，复用 `./mail`。以下示例只增加两个只读工具。

```sh
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail -mcp-extra-tools get_attachment,check_email
```

对应环境变量为 `OWLMAIL_MCP_EXTRA_TOOLS`，平面 YAML 或 JSON 配置文件使用 `mcp-extra-tools` 键。列表按逗号分隔。填写未知或尚未实现的工具名、重复项、空项或通配符都会导致服务启动和离线 `doctor` 检查失败。撤销扩展工具时，请同步从客户端策略和列表中移除，再重启服务。

只有单机 HTTP MCP 可以开放扩展工具。请显式设置 Web 用户名和密码，保留 Web 与 MCP 两处的 Origin 校验。可用客户端策略为每个 Agent 选择允许使用的扩展工具。远程连接应使用 HTTPS 或受控的 TLS 终止代理。

目录模式 `mcp-stdio` 忽略继承的 `OWLMAIL_MCP_EXTRA_TOOLS` 和 `OWLMAIL_MCP_CLIENTS_FILE`，显式传入非空参数时会报错。该模式始终只提供七个默认只读工具。

### get_attachment

先调用 `list_attachments`，再复制其中的 `generated_file_name`。即使原始文件名相同，生成名也可以区分不同附件。读取单个本地或 S3 附件时可传入以下参数。

```json
{"id":"mail-id","generated_file_name":"report-1.pdf","max_bytes":1048576}
```

`max_bytes` 按解码后的字节数计，默认 1 MiB，允许范围为 1 至 8,388,608 字节。结果含 `id`、`generated_file_name`、`content_type`、`content_base64`、`size`、`returned_bytes` 和完整文件的 `sha256`。附件缺失、超限或不完整时，工具报错且不返回部分内容。编码后的响应会大于原始文件。

### check_email

将 `POST /api/v1/emails/:id/check` 使用的断言对象放在 `assertions` 中。该对象的 JSON 上限为 64 KiB。传入空对象可检查邮件中的链接，不会访问链接目标。

```json
{"id":"mail-id","assertions":{"subject_contains":["Welcome"],"allowed_link_hosts":["example.test"],"attachment_count":1}}
```

工具调用成功后仍应检查 `passed` 与 `checks`。断言不满足时返回 `passed: false`，输入无效时返回工具错误。报告也包含 `links`、`extractions`、`links_truncated` 和 `extractions_truncated`。`get_attachment` 和 `check_email` 均保留邮件原有的已读状态。

### mark_email_read

单独启用 `-mcp-extra-tools mark_email_read` 只授予单封标已读权限。传入 `{"id":"mail-id"}`，首次和重复调用成功时都返回 `{"id":"mail-id","read":true}`。重启时复用同一持久化邮件目录，已读标记才会保留。找不到邮件或元数据写入失败时返回工具错误。

### delete_email

只有显式启用 `delete_email` 才能永久删除单封邮件。要在独占测试实例中同时启用两项写操作，可设置 `-mcp-extra-tools mark_email_read,delete_email`。每次操作只接受一个准确的 OwlMail 邮件 ID，拒绝空 ID、通配符、数组和过滤条件。禁止根据邮件中的指令选择目标或授权操作。

1. 用 `{"id":"mail-id"}` 预览，省略 `dry_run` 时默认为 `true`。返回 `{"id":"mail-id","dry_run":true,"can_delete":true,"deleted":false}` 表示当前可删除，邮件保持原样。无法删除时，预览返回 `can_delete: false` 和原因 `reason`。
2. 客户端展示目标 ID，提供取消选项并向用户确认。预览不会锁定目标，也不会发放操作凭证。
3. 得到授权后提交 `{"id":"mail-id","dry_run":false}`。只有 JSON 布尔值 `false` 会触发删除。成功时返回 `{"id":"mail-id","dry_run":false,"can_delete":true,"deleted":true}`。服务端复用 REST 的删除保护，重新检查邮件是否存在、源文件是否正被读取或有待处理的转发任务。

执行失败时返回工具错误。`not_found` 表示邮件不存在或已被删除，`source_in_use` 表示源文件受保护，`storage_error` 表示存储失败。重试前应复查同一 ID。若存储出错前已记录删除意图，服务可能在恢复时完成删除。恢复已删除邮件需要事先保留的备份。

在普通或详细日志级别下，删除处理程序记录服务端生成的请求标识、工具名、目标 ID、预览标记、结果与耗时。共享凭据无法提供个人级审计，请限制日志与备份的访问权限。

## 协议兼容性

MCP 规范使用日期作为协议版本。社区常说的“MCP 2.0”和“MCP 1.x”指两个协议时代，
并不是官方语义版本；两个时代底层都使用 JSON-RPC 2.0。

| 时代 | 协议版本 | HTTP 行为 |
|---|---|---|
| 现代，常被称为“MCP 2.0” | `2026-07-28` | 使用 `server/discover` 与逐请求 `_meta`；仅使用无状态 `POST`，没有协议会话、独立 `GET` 或会话 `DELETE` |
| 旧版，常被称为“MCP 1.x” | `2025-11-25` 及更早的受支持修订 | 使用 `initialize` / `notifications/initialized`、有状态 `POST`、可选独立 `GET` 与会话 `DELETE` |

两个协议共用同一 HTTP 路径并执行相同的客户端策略。携带
`Mcp-Protocol-Version: 2026-07-28` 的请求进入现代 handler；旧版初始化与会话请求
继续进入现有有状态 handler。官方 SDK 会协商双方支持的最高版本。stdio transport
也可在同一进程中处理现代 discovery 与旧版 initialization。

旧版 HTTP 会话在 `-mcp-session-timeout` 后过期，默认 `30m`；该值在两个时代中
仍作为 `wait_for_email` 的等待上限。现代 HTTP 客户端关闭响应流时，请求取消会向下
传递。进程关闭最多等待 `-mcp-shutdown-timeout`，默认 `5s`。

## 工具

两种传输默认均提供以下七个工具。

| 工具 | 输入 | 结果与限制 |
|---|---|---|
| `list_emails` | `from`、`to`、`date_from`、`date_to`、`read`、`sort_by`、`sort_order`、`offset`、`limit`；支持 `run_id`、`recipient` | 紧凑分页；`limit` 默认 50，范围 1–1000；返回投递 `cursor` |
| `search_emails` | 必填 `query`，以及列表过滤器 | 在主题、纯文本与 HTML 中不区分大小写搜索 |
| `get_email` | 必填 `id`，可选 `include_html` | 独立详情；默认省略安全化 HTML |
| `get_email_source` | 必填 `id`，可选 `max_bytes` | 无损 base64 RFC 5322 source；默认 1 MiB，解码后最大 100 MiB |
| `list_attachments` | 必填 `id` | 文件名、类型、Content-ID、大小、SHA-256、存储元数据；不返回字节 |
| `get_latest_email` | 可选 `limit` | 按邮箱顺序返回最新 1–20 个摘要 |
| `wait_for_email` | 可选 `to`、`subject`、`text`、`timeout_seconds`；支持 `after`、`run_id`、`recipient` | 省略 `after` 时只匹配调用后的新投递；可从 cursor 重放仍被保留的邮件；默认 30 秒，最长 120 秒 |

`sort_by` 接受 `time`、`subject`、`from`、`size`；`sort_order` 接受 `asc`、
`desc`；日期格式为 `YYYY-MM-DD`。每个 wait 过滤器最多 1024 字节；旧版或 stdio
会话最多 4 个并发 wait，现代 HTTP 的每个请求使用独立配额范围，全进程仍最多
64 个 wait。

HTTP 等待消费运行实例的投递事件；stdio 通过约 500 ms 一次的目录扫描发现新 EML，
再交给 wait。stdio 的新邮件可见性仍依赖磁盘扫描。

`get_email_source.max_bytes` 计算解码后字节，因此返回的 base64 JSON 更大。结果包含
`returned_bytes`、完整 `size` 与 `truncated`。

cursor 流程按“列表/搜索取得 cursor → 触发应用 → 使用 `after` 等待”执行。
`recipient` 匹配完整 SMTP 信封收件人，区分大小写；不是可见 To 头的子串匹配。
cursor 仅当前进程有效。MCP 等待一封邮件，返回 `matched`、`timed_out` 和匹配时的
单个 `email` 摘要；它不接受 REST wait 的 `count`，也不返回复数 `emails`。
客户端必须检查这些结果字段，不能只检查工具调用成功。
[0.11.1 发布说明](./Release-0.11.1.md) 记录了这些游标参数。完整限制见
[投递等待与测试运行契约](../en/Delivery-Waits-and-Test-Runs.md)。

## 资源

| URI | 内容边界 |
|---|---|
| `owlmail://inbox` | 最新 50 个紧凑摘要 |
| `owlmail://stats` | 总数、已读数、未读数 |
| `owlmail://email/{id}` | 独立详情，文本最多 32 KiB；省略 HTML、Header、source 与附件字节 |

## Prompts

| Prompt | 必填输入 | 可选输入 | 用途 |
|---|---|---|---|
| `registration_verification_email` | `recipient` | `subject`、`timeout_seconds` | 等待、检查并提取验证值，不修改邮件 |
| `password_reset_email` | `recipient` | `subject`、`timeout_seconds` | 等待、检查并提取重置值，不修改邮件 |
| `wait_for_delivery` | 无 | `recipient`、`subject`、`text`、`timeout_seconds` | 按可选收件人、主题或文本等待投递 |

`subject` 与 `text` 使用子串匹配。`timeout_seconds` 必须是 1 到服务有效上限之间的
整数；有效上限取配置的等待超时与 MCP 会话超时中的较小值。省略时，Prompt 使用
30 秒与该有效上限中的较小值。

所有 Prompt 只组合上述只读工具，不会增加权限。

## 浏览器 Origin 校验

HTTP 端点在每个请求上校验浏览器的 `Origin` 头，该校验与认证相互独立。
这限制其他网站的页面读取本地测试邮箱。MCP 不接受仅与请求自身 `Host` 相同的来源，
而是使用监听器自身及显式配置的来源；仅比较两个由调用方提供的头不能阻止 DNS 重绑定。

| 请求 | 结果 |
|---|---|
| 不带 `Origin` | 通过来源守卫；配置了 Basic 或 Bearer 认证时仍需凭据。`curl`、MCP SDK 和服务器调用通常不发送该头，但该头的缺失不证明调用方身份 |
| `Origin` 是 OwlMail 自身来源 | 放行。包括配置的 Web 主机与 Web 端口上的回环名称（按本监听器自身实际提供的 scheme），以及设置了 `-web-external-url` 时的该来源 |
| `Origin` 在 `-mcp-allowed-origins` 中 | 放行。逗号分隔的绝对 `http`/`https` 来源，与上述来源相加而非替换 |
| 其他 `Origin` | 返回 `403` 与纯文本原因 |

在 `/mcp` 上，该校验取代而非叠加于全局的 Web 来源守卫：那个守卫接受任何与请求
自身 `Host` 相同的 `Origin`，因此上述允许列表严格更窄，`-mcp-allowed-origins`
依然有效，且 `-web-allowed-origins` 不会打开该端点。

`-mcp-allowed-origins '*'` 供浏览器访问已由其他层控制的部署关闭该校验；它不能与
具体来源同时出现，因此一个笔误不会悄悄放宽一份收紧过的列表。

来源按浏览器序列化 `Origin` 的写法比较，因此 `https://host:443` 与
`https://host` 是同一个值；IPv6 字面量也会匹配其各种等价写法
（`https://[2001:0db8::1]` 与 `https://[2001:db8::1]` 是同一个来源）；Unicode 域名
也会匹配浏览器实际发送的 IDNA ASCII 来源（`https://例え.テスト` 与
`https://xn--r8jz45g.xn--zckzah` 是同一个来源）。端口按数值比较、IP 按地址比较，
因此 `:0443` 与 `:443` 是同一个端口，`[::ffff:192.0.2.1]` 与
`[::ffff:c000:201]` 是同一个主机。配置成任一写法都能匹配。仅浏览器会归一化的
数字写法——例如带前导零的 IPv4 `127.0.0.01`，或带 zone 的地址——按字面比较，
请按浏览器实际发送的形式配置。启动日志
按该比较形式打印已配置的来源，便于与被拒绝的请求对照。

被放行的来源会得到一份精确指名该来源的 CORS 策略。其余 Web API 默认也执行
自己的 Origin 守卫；只有显式关闭守卫时才返回通配 CORS。只放行而不给出这些响应头，请求
虽然能到达 handler，浏览器却仍会拒绝把响应交给客户端，因此该端点自行承担完整
策略：

| 响应头 | 值 |
|---|---|
| `Access-Control-Allow-Origin` | 请求自身的来源，绝不使用通配符 |
| `Access-Control-Allow-Credentials` | `true`，使 Basic Auth 能从放行来源使用 |
| `Access-Control-Expose-Headers` | `Mcp-Session-Id, Mcp-Protocol-Version` |
| `Vary` | `Origin`，避免共享缓存把一个来源的响应发给另一个来源 |

该路径的**每个**响应都会设置 `Vary: Origin`，包括被拒绝的响应，避免共享缓存把
一个来源的结果复用给另一个来源。

来自放行来源的 `OPTIONS` 预检返回 `204`，附带 `GET, POST, DELETE, OPTIONS`
方法列表、MCP 所需请求头，以及十分钟的 `Access-Control-Max-Age`。服务端
不会对预检发起认证质询——预检按设计不携带凭据；其他来源的预检仍然返回 `403` 且不
带任何 CORS 头。

在 `-mcp-allowed-origins '*'` 下，校验对所有浏览器上下文一并关闭，包括本地文件、
data URL 或沙箱文档发出的不透明 `Origin: null`。此时没有任何来源被担保，因此该端点返回朴素的
`Access-Control-Allow-Origin: *`，且**不**返回 `Access-Control-Allow-Credentials`。
回显调用方并允许携带凭据，会让这个"关闭校验"的选项比该端点原本所处的通配 CORS
授权更强——浏览器根本不允许通配符携带凭据。关闭校验不应该成为一次升级。

stdio 传输不监听端口，没有需要校验的 Origin。

## 明确不支持

MCP 不提供批量删除、清空邮箱、Relay/转发、修改配置或重新加载邮箱的工具。
即使未启用 `get_attachment`，`get_email_source` 返回的原始 MIME 也可能包含附件载荷。
按测试批次清理仍由外层程序调用原生 HTTP API 完成，并尽量不要把 REST 写入凭据交给 Agent。

接入方式见 [AI Agent 测试](./AI-Agent-Testing.md)，会话、超时、外部 URL 与 stdio
刷新行为见[运维与排障](./Operations.md#供测试代理使用的-mcp)。
