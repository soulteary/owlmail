# 集成测试示例

在仓库根目录执行命令，使用独立的一次性 OwlMail 实例并关闭外发。
示例仅依赖标准库，所有邮件都使用虚构的测试地址。

[MCP Go SDK 示例](mcp/README.zh-CN.md)覆盖默认只读流程和0.17.0 可选 HTTP 操作。
示例自行启动临时实例，无需先启动 Compose 服务。

## 启动稳定版

[Compose](compose.yaml) 固定使用 [OwlMail 0.17.0](../../docs/zh-CN/Release-0.17.0.md)，
仅在本机回环地址发布 SMTP 和 HTTP 端口，并等待 `/readyz` 就绪。如需复现同一镜像，
可将标签替换为验证过的 manifest digest。

```bash
docker compose -f examples/testing/compose.yaml up -d --wait
```

仓库的[集成工作流](../../.github/workflows/integration-examples.yml)使用
`go build ./cmd/owlmail` 编译当前检出的源码。游标、按批次筛选和邮件内容检查的
发布历史见 [0.11.1 发布说明](../../docs/en/Release-0.11.1.md)。

## 等待并验证本批次的邮件

选择 Node.js 18+、Python 3.10+ 或 `go.mod` 声明的 Go 版本。

```bash
node examples/testing/javascript/run-check.mjs
python3 examples/testing/python/run_check.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestRunCheck$'
```

1. 先记录投递游标，再向同一收件人发送两封主题相同、`X-OwlMail-Run-ID` 不同的邮件。
2. 依据 `after`、`run_id` 和精确的 SMTP 信封收件人 `recipient` 分别等待两个批次。
   检查 `timed_out`、返回的邮件和 `/check` 的 `passed` 字段。
3. 验证两种返回 HTTP 200 的失败情况。要求批次 A 收到两封时，等待超时且仅有一封匹配。
   用 B 的正文检查 A 时，断言失败。
4. 清理 A 后再次检查 B，再清理 B。两次都需要确认只删除了预期 ID、`failed` 为空数组
   且 `more_possible: false`。

批次 ID 仅用于分组，不提供访问隔离。异常失败时程序以非零状态退出，
可能留下便于排查的测试邮件。测试后销毁临时实例。详见[等待契约](../../docs/zh-CN/Delivery-Waits-and-Test-Runs.md)。

## 应用无法设置批次邮件头时使用轮询

```bash
node examples/testing/javascript/email-test.mjs
python3 examples/testing/python/email_test.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestCapturedEmail$'
```

这些示例使用唯一收件人和主题，在截止时间内轮询。如果 SMTP 已接受邮件，
但轮询在获得 ID 前失败，清理逻辑会按收件人和主题重新查找。所有示例均不清空邮箱。
两个 Go 测试都需要显式开启，常规的 `go test ./...` 无需启动服务。

## 覆盖端点或停止 Compose

三种语言均可使用以下环境变量指向其他独立测试实例。

```bash
TEST_SMTP_HOST=owlmail \
TEST_SMTP_PORT=1025 \
TEST_MAIL_API=http://owlmail:1080 \
node examples/testing/javascript/run-check.mjs
```

```bash
docker compose -f examples/testing/compose.yaml down
```

其他场景见[集成测试](../../docs/zh-CN/Integration-Testing.md)与[测试配方](../../docs/zh-CN/Testing-Recipes.md)。
