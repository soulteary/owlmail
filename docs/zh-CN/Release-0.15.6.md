# OwlMail 0.15.6

## 自 0.15.5 以来的变更

刷新 Go 依赖栈，包括 AWS SDK v2、Fiber v3.8.0、`kin-openapi`、MCP Go SDK
和共享的 OwlMail 支撑库。`golang.org/x/crypto` 升级到 v0.62.0，
`golang.org/x/net` 升级到 v0.65.0。

服务 API、配置键、持久化数据格式和命令行参数均未改变。

## 升级兼容性和回滚

对现有安装使用既有的[升级与回滚流程](https://github.com/soulteary/owlmail/blob/v0.15.5/docs/en/Release-0.15.5.md#upgrade-compatibility-and-rollback)。
由于本版本不改变持久化格式，应用回滚只需恢复到旧版可执行文件或镜像。

## 安装

发布工作流生成制品后，可使用以下命令。

```bash
docker pull ghcr.io/soulteary/owlmail:0.15.6
docker run --rm \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.15.6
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
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.15.6/owlmail-linux-amd64
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.15.6/checksums.txt
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.15.6/checksums.txt.sigstore.json
curl -fLO https://github.com/soulteary/owlmail/releases/download/v0.15.6/owlmail-licenses.tar.gz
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
  ghcr.io/soulteary/owlmail:0.15.6
```
