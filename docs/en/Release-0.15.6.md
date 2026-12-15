# OwlMail 0.15.6

## Changes since 0.15.5

Refresh the Go dependency stack, including the AWS SDK v2, Fiber v3.8.0,
`kin-openapi`, the MCP Go SDK, and the shared OwlMail support libraries.
`golang.org/x/crypto` advances to v0.62.0 and `golang.org/x/net` to v0.65.0.

The service APIs, configuration keys, persisted data formats and command-line
flags are unchanged.

## Upgrade compatibility and rollback

Use the existing [upgrade and rollback procedure](https://github.com/soulteary/owlmail/blob/v0.15.5/docs/en/Release-0.15.5.md#upgrade-compatibility-and-rollback)
on an existing installation. Because this release does not change persisted
formats, an application rollback only requires restoring the previous binary or
image version.

## Install

Use the following commands once the tagged release workflow has made the
artifacts available.

```bash
docker pull ghcr.io/soulteary/owlmail:0.15.6
docker run --rm \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.15.6
```

For repeatable deployment, record the published manifest digest and use
`ghcr.io/soulteary/owlmail@sha256:<digest>`.

## Release artifacts

- `checksums.txt` and `checksums.txt.sigstore.json`
- `owlmail-linux-amd64` and `owlmail-linux-amd64.spdx.json`
- `owlmail-linux-arm64` and `owlmail-linux-arm64.spdx.json`
- `owlmail-darwin-amd64` and `owlmail-darwin-amd64.spdx.json`
- `owlmail-darwin-arm64` and `owlmail-darwin-arm64.spdx.json`
- `owlmail-windows-amd64.exe` and `owlmail-windows-amd64.exe.spdx.json`
- `owlmail-licenses.tar.gz`
