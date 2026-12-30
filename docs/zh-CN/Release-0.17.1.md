# OwlMail 0.17.1

OwlMail 是面向开发者、CI 和 AI Agent 的自托管邮件测试与投递验证平台。

## 自 0.17.0 以来的变更

- 将 cli-kit、health-kit、logger-kit 和 version-kit 分别更新到 v1.9.6、v4.0.14、v3.0.12 和 v4.0.11。
- 更新 S3 和 HTTP 请求处理相关的 Go 依赖。源码构建继续使用 Go 1.27.5。
- 将 Bun 测试运行时更新到 1.5.0，将 golangci-lint 更新到 v2.16.0，并更新 Go 质量报告与发布工具。

## 升级兼容性和回滚

先停写，备份完整邮件目录、隐藏状态、配置和客户端策略。保留 0.17.0 的二进制文件或镜像。使用 0.17.1 启动单机实例后，检查健康状态并测试收取一封邮件。回退时先停写，核对待转发任务，恢复原程序和配套配置。必要时在隔离目录中还原完整备份。

如需固定部署版本，请按正式镜像的摘要使用 `ghcr.io/soulteary/owlmail@sha256:<digest>`。

## 安装

以下命令启动单机版，SMTP 和 Web 端口仅绑定在本机回环地址。

```bash
docker pull ghcr.io/soulteary/owlmail:0.17.1
docker run --rm \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.1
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
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.17.1/owlmail-linux-amd64
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.17.1/checksums.txt
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.17.1/checksums.txt.sigstore.json
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.17.1/owlmail-licenses.tar.gz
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
  ghcr.io/soulteary/owlmail:0.17.1
```
