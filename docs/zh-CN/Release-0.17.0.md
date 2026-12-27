# OwlMail 0.17.0

OwlMail 是面向开发者、CI 和 AI Agent 的自托管邮件测试与投递验证平台。

## 自 0.16.0 以来的变更

- 通过 [`-mcp-clients-file`](https://github.com/soulteary/owlmail/blob/v0.17.0/docs/zh-CN/MCP-Reference.md) 为 HTTP MCP 客户端分别设置 Bearer 令牌与工具清单。[双 Agent 示例](https://github.com/soulteary/owlmail/blob/v0.17.0/examples/testing/mcp/README.zh-CN.md)分别验证内容检查与标记已读。客户端仍共享一个邮箱。
- 迁移 MailDev 3.0.1 的自动转发规则前，用 [`owlmail check-relay-rules`](https://github.com/soulteary/owlmail/blob/v0.17.0/docs/zh-CN/Relay-Rule-Migration.md) 离线核对收件人。工具会报告新增放行和新增拦截。结果仅覆盖指定样本。
- 更新 [MailDev 对比和迁移说明](https://github.com/soulteary/owlmail/blob/v0.17.0/docs/zh-CN/Comparison-and-Migration.md)。转发超时后任务可能成功，重试前先查任务。单封删除遇到源文件保护时可能返回 409。
- 0.17.0 沿用单机发布流程。工作流先在 Linux amd64 和 arm64 原生运行器上验证镜像内置健康探针，通过后才为同一摘要添加镜像标签。[P03 私有暂存模板](https://github.com/soulteary/owlmail/blob/v0.17.0/scripts/release/p03/release.yml)保留备用。
- 正常构建仍拒绝 `-mode multiuser`。SIM-01 预演不能授予部署或发行权限。

## 升级兼容性和回滚

先停写，备份完整邮件目录、隐藏状态、配置与客户端策略。原有单机配置可以继续使用。HTTP MCP 仍默认关闭，目录 stdio 仍然只读。现有自动转发规则继续遵循 OwlMail 的匹配语义。

启用独立客户端授权时，显式设置 Web 用户名和密码，保留两处 Origin 检查。先在 `-mcp-extra-tools` 中选择允许的扩展，再在策略中分配给指定客户端。远程访问应使用 TLS。重启后逐个核对 `tools/list`。此时只有 MCP 路径改用 Bearer，Web 和 REST 保留原认证方式。需要隔离邮件内容时使用独立实例。

回退到 0.16.0 前先停写、核对待转发任务，关闭 HTTP MCP，重新评估共用凭据的影响。移除 `-mcp-clients-file`、`OWLMAIL_MCP_CLIENTS_FILE` 及等效的配置文件键。旧版本无法执行按客户端授权的限制。恢复原程序和配套配置，必要时在隔离目录还原完整备份。撤销令牌不能恢复已删除邮件。

对于没有 `Date` 头的邮件，重启后 API 返回的时间可能变化，0.16.0 也有同样表现。恢复核对应使用邮件 ID 和内容摘要。

## 安装

以下命令启动单机版，SMTP 和 Web 端口仅绑定在本机回环地址。

```bash
docker pull ghcr.io/soulteary/owlmail:0.17.0
docker run --rm \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.0
```

## 正式镜像与原生健康检查

如需固定部署版本，请使用 `ghcr.io/soulteary/owlmail@sha256:<digest>` 格式的镜像引用。以下命令按摘要拉取 0.17.0 已签名的多架构镜像。

```bash
docker pull ghcr.io/soulteary/owlmail@sha256:c3fd8d16c8e3c543c28e2ceb5cd3c5358009e7a845cccd856ffd1ef38b5f2597
```

[Linux amd64](https://github.com/soulteary/owlmail/actions/runs/52150633059/job/161265476179) 和 [Linux arm64](https://github.com/soulteary/owlmail/actions/runs/52150633059/job/161265476188) 原生运行器上的 Docker 均按镜像内置配置自动执行健康检查，状态达到 `healthy`。两个容器的 PID 1 均为 `/app/owlmail`，存活和就绪检查均通过，版本为 `0.17.0`，对应提交 [`1e75d3d699b5`](https://github.com/soulteary/owlmail/commit/1e75d3d699b508580810fa4a2838c705b22647f7)。

### Linux arm64 上的 Podman

在 Podman 5.8.3 实测中，GHCR 镜像包含健康检查配置，但容器没有自动继承。容器内置探针命令、SMTP 收信、API 读取与删除均通过。如果容器没有健康状态，可在创建时显式设置探针。以下配置已实测达到 `healthy`，退出码为 0。此示例使用临时邮箱，容器停止后会删除测试邮件。

```bash
podman run --rm \
  --health-cmd '/app/owlmail healthcheck --container' \
  --health-interval 30s --health-timeout 3s \
  --health-start-period 5s --health-retries 3 \
  -p 127.0.0.1:1025:1025 -p 127.0.0.1:1080:1080 \
  ghcr.io/soulteary/owlmail@sha256:c3fd8d16c8e3c543c28e2ceb5cd3c5358009e7a845cccd856ffd1ef38b5f2597
```

## 发布文件

- `checksums.txt` 与 `checksums.txt.sigstore.json`
- `owlmail-linux-amd64` 与 `owlmail-linux-amd64.spdx.json`
- `owlmail-linux-arm64` 与 `owlmail-linux-arm64.spdx.json`
- `owlmail-darwin-amd64` 与 `owlmail-darwin-amd64.spdx.json`
- `owlmail-darwin-arm64` 与 `owlmail-darwin-arm64.spdx.json`
- `owlmail-windows-amd64.exe` 与 `owlmail-windows-amd64.exe.spdx.json`
- `owlmail-licenses.tar.gz`

Linux amd64 下载、校验和启动示例：

```bash
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.17.0/owlmail-linux-amd64
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.17.0/checksums.txt
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.17.0/checksums.txt.sigstore.json
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.17.0/owlmail-licenses.tar.gz
grep ' owlmail-linux-amd64$' checksums.txt | sha256sum -c -
grep ' owlmail-licenses.tar.gz$' checksums.txt | sha256sum -c -
gh attestation verify owlmail-linux-amd64 --repo soulteary/owlmail
cosign verify-blob \
  --bundle checksums.txt.sigstore.json \
  --certificate-identity-regexp '^https://github.com/soulteary/owlmail/.github/workflows/release.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  checksums.txt
tar -xzf owlmail-licenses.tar.gz
chmod +x owlmail-linux-amd64
./owlmail-linux-amd64
```

重新分发二进制文件时，请一并保留解压后的 `owlmail-licenses/` 目录。

```bash
cosign verify \
  --certificate-identity-regexp '^https://github.com/soulteary/owlmail/.github/workflows/release.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/soulteary/owlmail:0.17.0
```
