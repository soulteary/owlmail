# OwlMail 0.17.1

OwlMail is a self-hosted email testing and delivery verification platform for developers, CI and AI agents.

## Changes since 0.17.0

- Upgrade cli-kit to v1.9.6, health-kit to v4.0.14, logger-kit to v3.0.12 and version-kit to v4.0.11.
- Refresh the Go modules used for S3 and HTTP request handling. Source builds continue to use Go 1.27.5.
- Update the Bun test runner to 1.5.0, golangci-lint to v2.16.0 and the Go reporting and release actions.

## Upgrade compatibility and rollback

Stop writes and back up the complete mail directory, including hidden state, configuration and client policies. Keep your 0.17.0 binary or image. Restart the standalone instance on 0.17.1, check its health and test one message. To roll back, stop writes, review pending relay jobs and restore the previous binary and matching configuration. Restore the backup in an isolated directory if needed.

For a repeatable deployment, pin the published image by digest using `ghcr.io/soulteary/owlmail@sha256:<digest>`.

## Install

Run the standalone server with SMTP and the web interface bound to localhost.

```bash
docker pull ghcr.io/soulteary/owlmail:0.17.1
docker run --rm \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.1
```

## Release artifacts

- `checksums.txt` and `checksums.txt.sigstore.json`
- `owlmail-linux-amd64` and `owlmail-linux-amd64.spdx.json`
- `owlmail-linux-arm64` and `owlmail-linux-arm64.spdx.json`
- `owlmail-darwin-amd64` and `owlmail-darwin-amd64.spdx.json`
- `owlmail-darwin-arm64` and `owlmail-darwin-arm64.spdx.json`
- `owlmail-windows-amd64.exe` and `owlmail-windows-amd64.exe.spdx.json`
- `owlmail-licenses.tar.gz`

Linux amd64 download, verification, and launch example:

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

Keep the extracted `owlmail-licenses/` directory with redistributed binaries.

```bash
cosign verify \
  --certificate-identity-regexp '^https://github.com/soulteary/owlmail/.github/workflows/release.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/soulteary/owlmail:0.17.1
```
