# 使用 MCP Go SDK 测试 OwlMail

[English](README.md) · [简体中文](README.zh-CN.md)

示例通过仓库 `go.mod` 固定的 MCP Go SDK 连接编译好的 OwlMail。
两种传输方式分别使用独立的临时空邮箱和随机本机回环端口，实际投递虚构 SMTP 邮件。
无需模型、API Key、已有邮箱或预先启动的服务。

## 两种传输方式的只读检查

在仓库根目录使用 `go.mod` 声明的 Go 版本。以下命令编译当前检出的源码，
分别验证 HTTP 和 stdio 默认提供的七个只读工具。

```sh
(
  set -eu
  scratch=$(mktemp -d)
  trap 'rm -f "$scratch/owlmail"; rmdir "$scratch"' EXIT
  go build -mod=readonly -o "$scratch/owlmail" ./cmd/owlmail
  OWLMAIL_MCP_TEST_BINARY="$scratch/owlmail" \
    go test -count=1 -timeout=90s -run '^TestReadOnlyAgent$' -v ./examples/testing/mcp
)
```

已有可信的可执行文件时，直接将测试命令中的 `$scratch/owlmail` 替换为其绝对路径。
示例使用 [OwlMail 0.17.0 的默认工具](../../../docs/zh-CN/MCP-Reference.md)。
未设置 `OWLMAIL_MCP_TEST_BINARY` 时跳过此测试。
[CI 任务](../../../.github/workflows/integration-examples.yml)会编译当前检出的源码，
并开启 Go 竞态检测运行同一个测试。

- **HTTP** 启动 SMTP 服务，并在 `/mcp` 开启带认证的 Streamable HTTP。
  测试程序生成一次性凭据。
- **stdio** 启动不提供 HTTP MCP 的 SMTP 服务，再启动独立的
  `owlmail mcp-stdio` 进程，扫描临时目录中已提交的 EML。
  即使读取同一组文件，观察进程也必须取得并使用自己的游标。

## 只读客户端验证内容

[客户端](agent_test.go)列出七个工具并检查其只读标注。每次投递前调用
`list_emails` 保存游标，触发 SMTP 后将 `after`、`run_id` 和精确的信封收件人
`recipient` 传给 `wait_for_email`。确认 `matched: true`、`timed_out: false`
和单个未读的 `email` 后，再调用 `get_email`。客户端使用实际 Web 端口和邮件 ID
核对返回的本机 `web_url`。

| 场景 | 可交给 Agent 的指令 | 预期结果 |
|---|---|---|
| 注册通知 | 检查验证链接的主机，不访问该链接。只返回 OwlMail 邮件查看链接。 | HTTPS 主机为 `accounts.example.test`，报告中的本机查看链接仅在测试期间有效。 |
| 密码重置 | 检查验证码是否为六位数字，只报告是否通过。 | 客户端只在内存中提取并核对虚构验证码。 |
| 账单附件 | 核对测试账单的文件名、类型和 SHA-256。 | `list_attachments` 返回 `invoice.csv`、`text/csv` 和与测试样本一致的摘要。 |
| 没有新投递 | 取得新游标，不发送邮件，等待一秒。 | `matched: false`、`timed_out: true`，没有 `email`。 |

[外层测试程序](fixture_test.go)独立查询 REST 接口，确认三封邮件仍在且均未读。
结束后停止进程并清理临时目录。邮件内容一律视为不可信数据。客户端不访问邮件中的链接，
不请求附件字节、原始 MIME 或邮箱变更。错误信息省略邮件内容、验证码、凭据和验证链接。
CI 不上传邮箱文件。测试只验证 SDK 的实际行为，未执行交互式 Agent 决策。

详见 [Agent 指南](../../../docs/zh-CN/AI-Agent-Testing.md)和
[投递等待契约](../../../docs/zh-CN/Delivery-Waits-and-Test-Runs.md)。

## 0.17.0 可选 HTTP 操作

请使用 OwlMail 0.17.0 或支持 `-mcp-extra-tools` 的可信构建。CI 的独立任务 `mcp-controlled` 使用[可操作客户端](controlled_test.go)
和专属临时邮箱，不连接已有服务。

在仓库根目录执行以下命令。要验证指定候选版本，先将 `OWLMAIL_MCP_CONTROL_BINARY`
设为该可执行文件的绝对路径，即可跳过构建。最后的 Go 集成测试读取本地 API 源码，
请使用与候选制品一致的提交。

```sh
(
  set -eu
  scratch=$(mktemp -d)
  trap 'rm -f "$scratch/owlmail"; rmdir "$scratch"' EXIT
  if [ -z "${OWLMAIL_MCP_CONTROL_BINARY:-}" ]; then
    OWLMAIL_MCP_CONTROL_BINARY="$scratch/owlmail"
    go build -mod=readonly -o "$OWLMAIL_MCP_CONTROL_BINARY" ./cmd/owlmail
  fi
  export OWLMAIL_MCP_CONTROL_BINARY
  git rev-parse HEAD
  shasum -a 256 "$OWLMAIL_MCP_CONTROL_BINARY"
  go test -race -count=1 -timeout=120s -run '^TestControlledAgent$' -v ./examples/testing/mcp
  go test -race -tags integration_examples -count=1 -timeout=240s -run '^TestRunCleanupBoundaries$' ./internal/api
)
```

客户端分别通过 HTTP 协商 `2026-07-28` 和 `2025-11-25`。测试服务配置一次性 Web
凭据，用 `-mcp-extra-tools` 仅开启以下四项扩展。客户端核对 11 个工具，并确认未认证请求返回 HTTP 401。

1. 使用 `check_email` 验证账单。故意传错断言时，要求返回 `passed: false`。
   将 `list_attachments` 给出的 `generated_file_name` 传给 `get_attachment`，
   只在内存中核对大小、内容和 SHA-256，复查两封邮件仍未读。
2. 对选中的账单调用两次 `mark_email_read`，独立查询 REST 核对已读状态。
3. 仅传 ID 调用 `delete_email` 预览。核对 `dry_run: true`、`can_delete: true` 和
   `deleted: false`，取消并确认原信仍在。重新预览，单独确认显示的 ID 后，用相同 ID
   和 `dry_run: false` 执行。核对 `deleted: true`、账单详情返回 HTTP 404，另一封对照信仍未读。
4. 移除扩展配置后重启，确认工具恢复为七个、四项扩展调用均被拒绝且邮箱状态不变。

[投递顺序测试](delivery_test.go)排除更早的同名信，分别验证等待前到信、等待中到信和重启后
旧游标失效。[Relay 保护测试](relay_test.go)在本机回环 SMTP 接收端接受收件人和正文之前暂停。
上次预览允许的删除应在执行时失败，再次预览应返回 `source_in_use`，按批次清理返回 HTTP 409，
两封邮件均保留。[Go 清理边界测试](../../../internal/api/api_run_cleanup_limits_test.go)
检查 `failed`，待源文件解除占用后重试，并验证 1,001 封邮件分两次清理时的 `more_possible`。

## 在终端交互确认

自动化测试使用预设的取消和确认决定。在本项目源码目录执行以下命令，可通过同一客户端
实际操作。首次输入 `cancel`，再次预览后核对并输入显示的完整测试邮件 ID 确认删除。
输入其他内容会终止测试。

```sh
(
  set -eu
  scratch=$(mktemp -d)
  trap 'rm -f "$scratch/owlmail" "$scratch/mcp.test"; rmdir "$scratch"' EXIT
  go build -mod=readonly -o "$scratch/owlmail" ./cmd/owlmail
  go test -race -c -o "$scratch/mcp.test" ./examples/testing/mcp
  OWLMAIL_MCP_CONTROL_BINARY="$scratch/owlmail" OWLMAIL_MCP_INTERACTIVE=1 \
    "$scratch/mcp.test" -test.v -test.timeout=90s -test.run '^TestControlledAgent$/^2026-07-28$'
)
```

发布前，用同一候选制品再跑上面的只读测试和[三种语言的示例](../README.zh-CN.md)。
记录提交、二进制摘要、工具名、用例结果、耗时和脱敏错误。日志中不要保留邮件、凭据或附件字节。
终端交互记录与模型行为评估分开保存。

## 两个 Agent 共用一个邮箱

使用 0.17.0 本地构建运行 [双客户端测试](clients_test.go)。测试自动分配回环端口，创建临时的 `-mcp-clients-file`，只写入两个随机令牌的 SHA-256 摘要和客户端策略。代码不会将 Web 凭据提供给 Agent。

- `checker` 使用 `list_emails` 与 `check_email` 校验测试邮件。直接调用 `mark_email_read` 会被拒绝，邮件仍未读。
- `triage` 根据同一邮件 ID 调用 `get_email` 和 `mark_email_read`。测试程序通过 REST 独立核对状态。

这两个客户端同时连接相同的实例，分别在 `2026-07-28` 和 `2025-11-25` 协议下复验。工具权限彼此独立，邮件仍然共享。请从源码根目录运行以下命令。

```bash
work="$(mktemp -d)"
go build -mod=readonly -o "$work/owlmail" ./cmd/owlmail
OWLMAIL_MCP_CONTROL_BINARY="$work/owlmail" \
  go test -race -count=1 -timeout=90s -run '^TestIndependentAgents$' -v ./examples/testing/mcp
```
