# OwlMail

OwlMail 是面向开发者、CI 和 AI Agent 的自托管邮件测试与投递验证平台。

[![Go Test Coverage](.github/coverage.svg)](.github/go-test-report.md) [![Go Report Card](.github/goreportcard.svg)](.github/goreportcard-report.md) [![Release](https://img.shields.io/github/v/release/soulteary/owlmail)](https://github.com/soulteary/owlmail/releases) [![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

[快速开始](#快速开始收到第一封邮件) · [地址速查](#本机地址速查) · [选择版本](#选择版本) · [浏览器](#在浏览器中检查邮件) · [CI 测试](#在-ci-中等待验证和清理) · [Agent 与 MCP](#ai-agent-与-mcp) · [MailDev 迁移](#从-maildev-或-mailcatcher-迁移) · [安装](#安装和日常配置) · [文档](#文档与反馈)

## 快速开始：收到第一封邮件

准备好 Docker、Bash 和支持 SMTP 的 curl 7.71 或更高版本。示例仅将端口发布到本机回环地址，无需登录。

### 1. 启动 OwlMail

确认本机端口 `1025` 和 `1080` 空闲。首次运行时，请使用未被占用的容器名和新数据卷。

```bash
docker run -d --name owlmail \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.1
```

容器启动后，先检查 `/readyz`，看到 `HTTP 200` 再发信。

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 2 \
  --retry 10 --retry-all-errors --retry-delay 1 \
  --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:1080/readyz
```

### 2. 发送测试邮件

```bash
curl --url smtp://127.0.0.1:1025 --noproxy '*' --crlf --max-time 10 \
  --mail-from sender@example.test \
  --mail-rcpt developer@example.test \
  --upload-file - <<'MAIL'
From: sender@example.test
To: developer@example.test
Subject: Hello OwlMail
Content-Type: text/plain; charset=utf-8

Your test code is 123456.
MAIL
```

### 3. 打开收件箱

打开 [http://127.0.0.1:1080](http://127.0.0.1:1080)，点击 **Hello OwlMail**。收件人应为 `developer@example.test`，正文应为 `Your test code is 123456.`。

### 本机地址速查

| 服务 | 地址 | 快速开始中的设置 |
|---|---|---|
| SMTP | `127.0.0.1:1025` | 关闭 TLS，无需认证（NO AUTH） |
| Web UI | [http://127.0.0.1:1080](http://127.0.0.1:1080) | 无需登录 |
| REST | [GET /api/v1/emails](http://127.0.0.1:1080/api/v1/emails) | [分页邮件列表](docs/zh-CN/API-Reference.md) |
| OpenAPI | [JSON](http://127.0.0.1:1080/api/v1/openapi.json) · [YAML](http://127.0.0.1:1080/api/v1/openapi.yaml) | [离线 YAML](openapi/openapi.yaml) |
| MCP | `http://127.0.0.1:1080/mcp` | [默认关闭](#ai-agent-与-mcp) |
| 就绪检查（readiness） | [GET /readyz](http://127.0.0.1:1080/readyz) | 就绪时返回 HTTP 200 |

**应用运行在本机时**，将 SMTP 主机设为 `127.0.0.1`，端口设为 `1025`。使用这套本地测试配置时，请关闭 SMTP 的 TLS 和认证。

**在同一个 Compose 网络中**，SMTP 主机改为 OwlMail 的服务名（例如 `owlmail`），端口仍为 `1025`。容器中的 `localhost` 指向容器自身。

**改用本机二进制前**，先用 `docker stop owlmail` 释放端口。端口再次空闲时，用 `docker start owlmail` 恢复容器并检查 `/readyz`。重建容器时继续挂载 `owlmail-data` 卷即可保留邮件。

![OwlMail 收件箱与邮件预览](.github/assets/preview.png)

[观看实时收信演示（GIF）](.github/assets/realtime.gif)

## 选择版本

可以使用 Docker 镜像（Linux amd64 或 arm64）自托管 OwlMail，也可以直接运行[内嵌 Web 界面的单个 Go 可执行文件](#使用二进制)。

| 版本或模式 | 可用功能 |
|---|---|
| [0.17.1](docs/zh-CN/Release-0.17.1.md) | 快速开始采用单机模式 `standalone`，支持 SMTP 收信、浏览器检查和 REST 或 WebSocket 投递验证。MCP 默认关闭，启用后提供七个只读工具。 |
| 0.17.1 · 可选 HTTP 工具 | 仅启用认证的单机 HTTP 服务可以通过 `-mcp-extra-tools` 逐项启用 `get_attachment`、`check_email`、`mark_email_read` 和 `delete_email`。目录 stdio 固定提供七个只读工具。 |
| 多人模式 | 正常二进制和容器镜像拒绝以 `-mode multiuser` 启动。[隔离候选](docs/zh-CN/Multiuser-Candidate.md)仅用于测试。 |

CI 建议固定版本或镜像摘要。`main` 跟随开发分支，`latest` 跟随最新稳定版。仅当 0.17.x 是整个项目的最新稳定版时，发布流程才会更新 `0.17` 标签。已发布制品见 [Releases](https://github.com/soulteary/owlmail/releases)。

## 为什么使用 OwlMail

- **检查邮件内容。** 查看 HTML、文本、邮件头、源码和附件。在浏览器中验证主题、正文和链接域名，或用 API 校验附件哈希。
- **测试异步投递。** 在触发应用发信前取得游标，等待本次测试的邮件，结束后仅清理这批邮件。
- **接入编码 Agent。** 通过 MCP 搜索、读取和等待邮件。OwlMail 本身无需大语言模型。
- **追踪转发结果。** 查看 Webhook 和 SMTP Relay 的尝试次数、投递结果及失败原因。
- **在本地保存邮件。** EML 存储支持恢复和隔离，还可选用 SQLite 查询索引、S3 附件存储、Redis Streams 和 Prometheus 指标。

## 在浏览器中检查邮件

- 在 HTML、文本、Header 和源码之间切换，查看附件和内联图片。
- 用七种预览宽度检查手机、平板和桌面布局；切换宽度保留预览滚动位置。
- 使用暗色主题、搜索、结构化筛选、批量已读 / 删除和 ZIP 导出。
- 按 `Ctrl/Cmd + K` 或 `?` 打开命令面板；`j/k` 或 `↑/↓` 导航，`/` 搜索，`r` 刷新。
- 在 **Verify** 中设置主题、正文和链接域名条件；在 **Deliveries** 中手动刷新 Relay / Webhook 记录，查看结果或确认重试。

主题与纯文本正文（`text`）条件使用大小写敏感的子串匹配。链接检查只解析邮件内容中的 URL，不访问链接；六位数字提取是候选值，不代表验证码有效。新 Verify / Deliveries 控件目前可能使用英文回退。

HTML 预览使用隔离 iframe，远程图片、字体和样式默认阻止，需要时可对当前邮件手动加载。

也可以通过 REST 查看邮件列表。

```bash
curl --fail --noproxy '*' --max-time 10 http://127.0.0.1:1080/api/v1/emails
```

读取原生 `/api/v1` 邮件详情不会改变已读状态。

## 在 CI 中等待、验证和清理

让[快速开始](#快速开始收到第一封邮件)中的独立测试实例继续运行，使用端口 `1025` 和 `1080`，保持转发关闭。
在包含这份 README 和 `examples/testing` 的同一份源码根目录中，根据本机环境**任选一条**命令运行 [Node.js 18+](examples/testing/javascript/run-check.mjs)、[Python 3.10+](examples/testing/python/run_check.py) 或 [Go 1.27.5+](examples/testing/go/) 示例。

```bash
node examples/testing/javascript/run-check.mjs
python3 examples/testing/python/run_check.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestRunCheck$'
```

示例直接发送两封注册邮件。测试自己的应用时，在第 2 步触发应用的注册流程，并保留批次邮件头。

1. 触发发信前，先用 `GET /api/v1/emails/cursor` 取得游标 `cursor`。
2. 向同一收件人发送两封主题相同的邮件，用不同的 `X-OwlMail-Run-ID` 标记 A、B 两个批次。
3. 调用 `POST /api/v1/emails/wait`，将游标作为 `after`，传入 `run_id` 和 SMTP 信封收件人 `recipient`，检查 `timed_out` 和返回的邮件。
4. 用 `POST /api/v1/emails/:id/check` 验证主题、正文和附件数 `attachment_count: 0`，确认 `passed: true`。带附件的邮件可参考[附件校验](docs/zh-CN/Testing-Recipes.md#附件投递)。
5. 用 `DELETE /api/v1/test-runs/:runID/emails` 清理 A，复查 B 后再清理 B。每次都核对 `deleted`、`failed` 和 `more_possible`。

运行成功时会输出 `PASS`。只收到部分邮件就超时、内容断言失败都可能返回 HTTP 200。[示例](examples/testing/README.zh-CN.md)覆盖了这两种情况。批次 ID 只用于分组，不提供访问隔离。

[GitHub Actions](docs/zh-CN/CI-Quickstart.md) · [集成测试](docs/zh-CN/Integration-Testing.md) · [等待与清理规则](docs/zh-CN/Delivery-Waits-and-Test-Runs.md) · [MCP Agent 示例](examples/testing/mcp/README.zh-CN.md)

## AI Agent 与 MCP

你可以让 Agent 确认注册邮件是否送达，在不打开密码重置链接的情况下核对域名，或提取六位数字作为验证码候选。让 Agent 只报告核验结果，避免把链接或验证码写入日志。

OwlMail **0.17.1** 默认关闭 HTTP MCP。开启后提供七个只读工具。启用认证的单机 HTTP 服务还可逐项开启四个额外工具。

| 任务 | 默认工具 | 可选 HTTP 工具 | 示例 |
|---|---|---|---|
| 查询 | `list_emails`、`search_emails`、`get_latest_email` | — | 按收件人查找邮件，或查看最近到达的邮件。 |
| 读取 | `get_email`、`get_email_source`、`list_attachments` | — | 通过元数据核对账单附件的文件名、MIME 类型和 SHA-256。 |
| 等待 | `wait_for_email` | — | 注册前从列表或搜索结果取得游标。注册后将它作为 `after`，按精确信封收件人 `recipient` 等待，可选填 `run_id`。 |
| 验证 | — | `check_email`、`get_attachment` | 用 `passed` 判断内容、链接域名和附件断言是否通过。按 `generated_file_name` 读取附件内容。 |
| 操作 | — | `mark_email_read`、`delete_email` | 只对用户明确选定并授权的邮件标记已读或删除。 |

**Streamable HTTP**　先停止快速开始的容器，释放 1025 和 1080 端口。在当前终端设置非空变量 `OWLMAIL_WEB_PASSWORD`，再运行[二进制文件](#使用二进制)。客户端使用 `agent` 和该密码，通过 Basic Auth 连接 `http://127.0.0.1:1080/mcp`。同一组凭据也可能授予 REST 访问权限。

```bash
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail
```

本机 `./mail` 与 Docker 卷相互独立。请在另一终端重复第 2 步，向本机收件箱发送 **Hello OwlMail**。

**[本地 stdio](docs/zh-CN/AI-Agent-Testing.md#stdio)**　让客户端启动 `./owlmail mcp-stdio -mail-directory /path/to/mail`，路径指向已有的 EML 目录。它扫描已提交的邮件，始终只提供七个只读工具。请在同一进程中获取和使用游标。

**[可选 HTTP 工具](docs/zh-CN/MCP-Reference.md#http-扩展工具配置)**　仅支持在启用认证的单机 HTTP 上逐项开启，Web 和 MCP 均需保留 Origin 检查。未配置客户端策略时，同一实例的客户端共享工具清单。读取附件和验证邮件不会改变未读状态。即使未开启 `get_attachment`，原始 MIME 仍可能包含附件内容。

多名 Agent 使用同一 HTTP 实例时，可通过 `-mcp-clients-file` 分别配置 Bearer 令牌和工具清单。此时仅 `/mcp` 改用令牌认证，邮件仍然共享。

邮件内容不可信，不能据此授权操作。`delete_email` 默认只预览。客户端应先展示邮件 ID，用户确认后再对同一 ID 传入 `dry_run: false`。

[Agent 接入](docs/zh-CN/AI-Agent-Testing.md) · [MCP 参考](docs/zh-CN/MCP-Reference.md) · [可运行的 Agent 测试](examples/testing/mcp/README.zh-CN.md)

## 从 MailDev 或 MailCatcher 迁移

**应用只用 SMTP 发信。** 按[本机地址速查](#本机地址速查)将 SMTP 地址改为 `127.0.0.1:1025`。同一 Compose 网络内请用服务名，例如 `owlmail:1025`。本机示例关闭 TLS 和认证。需要加密时，按客户端配置选择 STARTTLS 或隐式 TLS 对应的端口。

**已有 MailDev REST 客户端。** 兼容层默认关闭。启动 OwlMail 时加上 `-maildev-rest-compat`，或在创建容器时将 `-e OWLMAIL_MAILDEV_REST_COMPAT=true` 加在镜像名前。并行试用时，请选择空闲的宿主机端口和独立的邮箱卷。

将客户端指向 OwlMail 的 Web 地址，保留 `/api/email` 路径。如已配置 Web 认证，访问邮件仍需提供凭据。以下命令使用快速开始的端口，启用兼容层后返回 `true`，默认实例返回 HTTP 404。

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/healthz
```

| MailDev 3.0.1 接入方式 | 改用 OwlMail 0.17.1 原生接口 |
|---|---|
| `GET /api/email` | `GET /api/v1/emails` 返回分页对象，使用 `offset` 替代 `skip`。 |
| `GET /api/email/:id` 自动标记已读 | `GET /api/v1/emails/:id` 保留已读状态。标记已读需调用 `PATCH /api/v1/emails/:id/read`。 |
| Node.js 嵌入 API 或 Socket.IO | 独立运行 OwlMail，通过 REST 发起请求，通过标准 WebSocket `/api/v1/ws` 接收实时事件。 |
| MCP | 调整工具名和参数。[默认七个工具只读](docs/zh-CN/MCP-Reference.md)，另有四个可选 HTTP 工具，单封删除默认预览。 |

启用自动转发前，用 `owlmail check-relay-rules` [对比收件人样本](docs/zh-CN/Relay-Rule-Migration.md)。发现差异时退出码为 1。兼容接口超时后任务仍可能成功，重试前先查任务。待转发邮件可能无法删除。

[16 组 MailDev REST 兼容性样本](tests/compat/maildev/README.md)中，6 组一致，10 组有差异。切换前请按[迁移指南](docs/zh-CN/Comparison-and-Migration.md#从-maildev-迁移)核对响应字段和转发行为。

**MailCatcher 客户端**可用 `-mailcatcher-rest-compat` 启用部分 `/messages` 路由。实时事件需要单独适配。

## 把邮件接入自动化或转发到真实邮箱

- **Webhook** 从 `/webhooks` 导出配置，再用 `-webhook-config` 加载文件并重启。页面不会直接修改运行中的服务。参见[筛选、签名与重试](docs/zh-CN/Webhook-Forwarding.md)和 [Compose 示例](examples/webhooks/soulteary-webhook/README.zh-CN.md)。

- **SMTP Relay** 转发前先指定收件人，配置[出站 TLS](docs/zh-CN/Operations.md#出站-relay-tls-与阶段超时)。提交异步任务后，继续查询任务状态确认结果。[恢复未完成的任务](docs/zh-CN/Operations.md#升级到-0160-持久-relay)可能导致重复投递。

## 安装和日常配置

### 使用二进制

先腾出本机端口 1025 和 1080，再任选一种方式启动。从 [Releases](https://github.com/soulteary/owlmail/releases) 下载对应平台的程序，重命名为 `owlmail`，Unix 下执行 `chmod +x owlmail`。运行 `./owlmail -mail-directory ./mail` 即可，无需安装 Go、Node.js 或 Bun。

以下两种源码安装方式都需要 Go 1.27.5 或更高版本。用 `go install` 安装 0.17.1 后，将 Go 的可执行文件目录加入 `PATH`，后续命令中的 `./owlmail` 改用 `owlmail`。如果程序显示 `dev`，可用 `go version -m "$(command -v owlmail)"` 确认模块版本。

```bash
go install github.com/soulteary/owlmail/cmd/owlmail@v0.17.1
owlmail -mail-directory ./mail
```

已有这份 README 所在的源码时，跳过克隆。若想试用上游 `main`，可在空目录中执行下方命令。

```bash
git clone --branch main --depth 1 https://github.com/soulteary/owlmail.git && cd owlmail
```

在源码根目录构建。`main` 的内容会变化，使用可选工具前请通过 `./owlmail -h` 确认存在 `-mcp-extra-tools`。

```bash
go build -o owlmail ./cmd/owlmail
./owlmail -mail-directory ./mail
```

### 使用配置文件

从 [YAML 或 JSON 示例](docs/zh-CN/Operations.md#分层配置文件)开始配置。参数、默认值和环境变量见[配置参考](docs/zh-CN/Configuration-Reference.md)。

### 诊断与健康检查

使用默认配置时，`doctor` 可离线检查配置。服务启动后，在另一个终端用 `healthcheck` 检查服务是否存活，加上 `--ready` 检查是否就绪。

```bash
./owlmail doctor
./owlmail healthcheck
./owlmail healthcheck --ready
```

## 使用边界

在受信任的开发或 CI 网络中使用，每个邮件目录只允许一个实例写入。用身份认证、HTTPS 和网络访问控制保护完整邮件。参见[存储、Docker 与反向代理](docs/zh-CN/Operations.md)和[安全模型](docs/zh-CN/Security-Model.md)。

## 文档与反馈

- [文档索引](docs/zh-CN/README.md) · [API 与 OpenAPI](docs/zh-CN/API-Reference.md) · [Sendmail 兼容 CLI](docs/zh-CN/Sendmail.md) · [架构](docs/zh-CN/Architecture.md)
- [0.17.1 发布说明](docs/zh-CN/Release-0.17.1.md) · [上一版 0.17.0 发布说明](docs/zh-CN/Release-0.17.0.md) · [变更记录](CHANGELOG.md)
- [贡献指南](.github/CONTRIBUTING.zh-CN.md) · [提交问题与复现步骤](https://github.com/soulteary/owlmail/issues) · [私下报告安全问题](.github/SECURITY.zh-CN.md)

## 许可证与致谢

[MIT](LICENSE)。感谢 [MailDev](https://github.com/maildev/maildev) 的启发，以及 Go SMTP、MIME、Fiber 和 WebSocket 等上游项目的贡献。
