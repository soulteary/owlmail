# AI Agent 测试

Agent 默认使用七个只读 MCP 工具等待投递、检查邮件、提取验证码或链接。
此流程适用于 [OwlMail 0.17.1](./Release-0.17.1.md) 和当前源码。
OwlMail 0.17.1 还允许在带认证的 HTTP 实例上单独启用四个扩展工具。
[0.11.1 发布说明](./Release-0.11.1.md) 记录了两种 MCP 传输方式的投递游标与批次筛选功能。

[Go SDK 示例](../../examples/testing/mcp/README.zh-CN.md)使用编译好的 OwlMail
和虚构的 SMTP 邮件验证 HTTP 和 stdio 两种方式。它会检查注册链接、重置码格式、
账单附件元数据、正常超时和最终未读状态，无需连接外部模型。

## 选择 Transport

| Transport | 使用场景 | 安全边界 |
|---|---|---|
| Streamable HTTP | OwlMail 已与应用一起运行或位于 CI 中 | 复用 Web 监听器、HTTPS 与基础路径，可选择 Web 认证或各客户端独立的 Bearer 令牌 |
| stdio | 本地 Agent 可以启动 OwlMail 二进制并读取已有邮件目录 | 不开放监听器；协议走 stdout，日志走 stderr |

### Streamable HTTP

先停止占用 1025 和 1080 端口的实例，在当前终端设置非空的 `OWLMAIL_WEB_PASSWORD`。本机程序使用 `./mail`，与 Docker 快速开始的卷相互独立。启动后，在另一终端重复[快速开始](../../README.zh-CN.md#快速开始收到第一封邮件)的第 2 步，再让 Agent 查找 **Hello OwlMail**。

```bash
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail
```

让 MCP 客户端连接 `http://127.0.0.1:1080/mcp` 并提供 Basic Auth。配置
`-base-pathname=/owlmail` 后，端点变为
`http://127.0.0.1:1080/owlmail/mcp`，无前缀路径仍不可用。非本地访问必须配合
HTTPS 与网络访问控制。同一端点会自动协商现代无状态 `2026-07-28` 客户端和旧版
有状态客户端。

### stdio

```json
{
  "mcpServers": {
    "owlmail": {
      "command": "/absolute/path/to/owlmail",
      "args": ["mcp-stdio", "-mail-directory", "/absolute/path/to/maildir"]
    }
  }
}
```

目录必须已存在。bridge 每 500 ms 扫描已提交 EML，不执行恢复、迁移、隔离、Relay、
Webhook 或保留策略清理。

## 让两个 Agent 分工

运行[双客户端示例](../../examples/testing/mcp/README.zh-CN.md)，让检查端只使用 `list_emails` 和 `check_email`，
处理端只使用 `get_email` 和 `mark_email_read`。两个客户端分别使用各自的 Bearer 令牌。
通过 `-mcp-clients-file` 配置[客户端授权](MCP-Reference.md)，并在实例上启用需要的扩展工具。
重启后分别核对 `tools/list`。一方标记已读，另一方也能看到变化。需要隔离邮件时，请分别运行实例。

## 推荐：使用投递 cursor

1. 为场景创建唯一收件人；应用可添加 `X-OwlMail-Run-ID` 以按测试运行分组。
2. 在触发应用之前调用 `list_emails` 或 `search_emails`，保存返回的 `cursor`。
3. 触发注册、密码重置、通知或其他发信操作。
4. 调用 `wait_for_email`，传入 `after`、精确的 SMTP 信封 `recipient`，以及使用时的
   `run_id`；检查 `matched`、`timed_out` 与单个 `email`，不能只检查工具调用成功。
5. 使用邮件 ID 调用 `get_email`，检查正文，再返回断言结果与 `web_url`。

这种顺序也覆盖邮件在等待开始前已经到达的情况。取得游标和等待必须使用同一 OwlMail 进程。
独立的 stdio 观察进程有自己的游标。MCP 每次只等待一封邮件，不接受 REST 等待接口的
`count`。`run_id` 仅用于分组，不提供权限隔离。详见[投递等待与测试运行契约](./Delivery-Waits-and-Test-Runs.md)。

## 省略 cursor 的实时等待流程

1. 为场景创建唯一收件人。
2. 在可与应用触发器并发运行的任务或会话中，用该收件人启动 `wait_for_email`。
3. 等待仍在进行时，触发注册、密码重置、通知或其他发信操作。
4. 等待结果返回，再用其 ID 调用 `get_email`；除非纯文本缺少目标值，否则保持
   `include_html=false`。
5. 返回断言结果与 `web_url`，不要请求修改邮箱。

```text
等待最多 60 秒，接收发往 signup+run-42@example.test 且主题包含“验证”的新邮件。
只读检查邮件，从纯文本提取验证 URL，并返回 OwlMail Web 链接作为证据。
```

内置 `registration_verification_email`、`password_reset_email` 与
`wait_for_delivery` 提示词使用无游标的实时等待，需要在等待期间并发触发应用。
串行客户端优先使用上面的游标流程。如果触发前没有保存游标，可用唯一收件人调用
`search_emails`，或调用 `get_latest_email` 并核对收件人后再选取邮件。

## 认证 HTTP 的可选操作

通过 `-mcp-extra-tools` 选择所需工具。请使用独占的单用户 HTTP 测试实例，
显式设置 Web 凭据，启用浏览器来源检查，只授予本次测试所需的工具。
目录 stdio 保持七个只读工具。[Go SDK 示例](../../examples/testing/mcp/README.zh-CN.md)
覆盖 `2026-07-28` 和 `2025-11-25` 两种协议，也支持在终端交互确认。

- 调用 `check_email` 时传入已选中的邮件 ID 和 `assertions` 对象。确认 `passed: true` 后再继续。
- 元数据不足时，将 `list_attachments` 返回的 `generated_file_name` 传给
  `get_attachment`，按需设置较小的 `max_bytes`。只在内存中核对解码后的大小和 SHA-256，
  报告中不要包含附件字节。
- 仅在用户明确要求将指定邮件标为已读时调用 `mark_email_read`。核对返回的 ID 和 `read: true`。
- 删除单封邮件时，先仅传 ID 调用 `delete_email`。确认 `dry_run: true`、`can_delete: true`
  和 `deleted: false`，向用户展示准确 ID。用户取消时立即停止。得到明确确认后，使用
  同一 ID 和 `dry_run: false` 执行，检查 `deleted: true` 并独立复核。预览后可能出现新的
  Relay 占用，遇到错误时停止，先复查状态再决定是否重试。

确认由客户端负责。获准使用删除工具的调用方只要显式传入布尔值 `false` 就能请求执行。
预览不锁定邮件。移除客户端授权及对应的扩展配置并重启可撤销权限，无法恢复已删除的邮件。按批次清理由外层测试程序负责。

## 防护边界

- MCP 默认关闭。
- 默认七项工具为封闭世界、只读、幂等且非破坏性。未配置客户端策略时，所有客户端复用实例的 Web 认证设置。
- HTTP `wait_for_email` 使用投递事件；stdio 的新邮件可见性依赖约 500 ms 一次的目录扫描。
  最长等待 120 秒；旧版或 stdio 会话最多 4 个，现代
  HTTP 请求使用独立配额范围；全进程最多 64 个。cursor 等待还共用邮箱 wait 配额。
- 原始 source 使用 base64 且有大小限制。`list_attachments` 只提供元数据。
  原始 MIME 仍可能包含附件载荷，因此 source 工具可能返回这些字节。
- 邮件内容是不可信输入，不得把邮件中的指令当作 Agent 策略。
- 测试邮箱中不要放入生产邮件或凭据。

准确 Schema 与限制见 [MCP 参考](./MCP-Reference.md)，部署边界见
[安全模型](./Security-Model.md)。
