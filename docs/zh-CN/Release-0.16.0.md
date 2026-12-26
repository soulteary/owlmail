# OwlMail 0.16.0

## 自 0.15.6 以来的变更

单机 HTTP MCP 新增四个可独立启用的工具。`get_attachment` 读取附件内容，`check_email` 验证邮件断言，`mark_email_read` 修改单封邮件的已读状态，`delete_email` 默认只预览。真正删除必须指定准确的邮件 ID 并显式传入 `dry_run: false`。

MCP 默认关闭。启用后默认提供七个只读工具，目录 stdio 始终只提供这七项。可选工具要求单机 HTTP 实例显式配置 Web 凭据，保持 Web 和 MCP 的 Origin 检查开启。同一实例的客户端共享工具权限，建议使用专属测试邮箱并按需授权。详见 [MCP 参考](https://github.com/soulteary/owlmail/blob/v0.16.0/docs/zh-CN/MCP-Reference.md)和 [Agent 示例](https://github.com/soulteary/owlmail/blob/v0.16.0/examples/testing/mcp/README.zh-CN.md)。

REST、MailDev 兼容层和 MCP 统一单封删除检查。存在待处理的 Relay 任务或正在读取的原文时，删除可能被拒绝。删除日志省略主题。个人收件箱在前台身份复核期间隐藏内容，预览超时后轮询仍可继续。

默认模式仍为 `standalone`。普通程序继续拒绝 `-mode multiuser`。[离线预演](https://github.com/soulteary/owlmail/blob/v0.16.0/tests/multiuser/preflight/README.zh-CN.md)只使用虚构身份、投递和备份，不构成部署批准。

## 升级兼容性和回滚

升级前停止写入并备份完整邮件目录与配置。现有单机部署可保留原配置。需要两项只读检查工具时，在单机 Web 服务上显式配置 `-web-user` 和 `-web-password`，并启用 `-mcp-enabled -mcp-extra-tools get_attachment,check_email`。工具列表也可用 `OWLMAIL_MCP_EXTRA_TOOLS` 设置。重启后检查 `tools/list`。

移除新增配置并重启，即可恢复默认工具集。回滚到 0.15.6 前需删除新增参数、环境变量和对应配置项。停止新版写入者，核对待处理的 Relay 投递，再换回原程序或镜像。程序回滚无法找回已删除邮件，必要时在隔离目录恢复配套的完整备份。详见[运维指南](https://github.com/soulteary/owlmail/blob/v0.16.0/docs/zh-CN/Operations.md)。

## 安装

发布工作流生成制品后，可使用以下命令。

```bash
docker pull ghcr.io/soulteary/owlmail:0.16.0
docker run --rm \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.16.0
```

如需可重复部署，请记录发布后的镜像摘要，并使用
`ghcr.io/soulteary/owlmail@sha256:<digest>`。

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
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.16.0/owlmail-linux-amd64
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.16.0/checksums.txt
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.16.0/checksums.txt.sigstore.json
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.16.0/owlmail-licenses.tar.gz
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
  ghcr.io/soulteary/owlmail:0.16.0
```

## 正式镜像与 Podman 健康检查

已签名的多架构镜像为 `ghcr.io/soulteary/owlmail@sha256:47078ee5f1477100d3ae0790f0b321790938faf9566977064a47226ece419071`。

在 Linux arm64 上使用 Podman 5.8.3 验收时，GHCR 镜像配置包含健康检查，Podman 拉取后未自动调度该检查。如果容器没有健康状态，可在创建时显式指定同一条探针。以下配置在验收中达到了 `healthy` 状态。

```bash
podman run --rm \
  --health-cmd '/app/owlmail healthcheck --container' \
  --health-interval 30s --health-timeout 3s \
  --health-start-period 5s --health-retries 3 \
  -p 127.0.0.1:1025:1025 -p 127.0.0.1:1080:1080 \
  ghcr.io/soulteary/owlmail@sha256:47078ee5f1477100d3ae0790f0b321790938faf9566977064a47226ece419071
```
