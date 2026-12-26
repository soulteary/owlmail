# OwlMail 0.16.0

## Changes since 0.15.6

Standalone HTTP MCP gains four tools that you enable individually. `get_attachment` retrieves attachment bytes and `check_email` evaluates assertions on a message. `mark_email_read` changes one message's read state. `delete_email` previews by default and requires an exact message ID and explicit `dry_run: false` to delete.

MCP stays off by default. Enabling it exposes seven read-only tools. The directory-backed stdio server always has those seven. Optional tools require standalone HTTP with explicit Web credentials and Web and MCP Origin checks enabled. The selection applies to every client on the instance. Use a dedicated inbox and grant only the operations a test needs. See the [MCP reference](https://github.com/soulteary/owlmail/blob/v0.16.0/docs/en/MCP-Reference.md) and [agent examples](https://github.com/soulteary/owlmail/blob/v0.16.0/examples/testing/mcp/README.md).

Single-message deletion shares checks across REST, the MailDev facade and MCP. A pending Relay job or an active source reader can prevent deletion. Deletion logs omit the message subject. Browser improvements hide personal mail during foreground identity checks and allow polling to resume after a preview times out.

The default remains `standalone`. Normal binaries still refuse `-mode multiuser`. The [offline rehearsal](https://github.com/soulteary/owlmail/blob/v0.16.0/tests/multiuser/preflight/README.md) uses fictional accounts, deliveries and backups. It grants no deployment approval.

## Upgrade compatibility and rollback

Stop the writer and back up the complete mail directory and configuration before upgrading. Existing single-user deployments can keep their configuration. To try only the inspection tools, configure `-web-user` and `-web-password` explicitly on the standalone Web listener and enable `-mcp-enabled -mcp-extra-tools get_attachment,check_email`. The environment variable for the tool list is `OWLMAIL_MCP_EXTRA_TOOLS`. Restart and verify `tools/list`.

Remove the new setting and restart to return to the default tool set. Before rolling back to 0.15.6 remove the flag, environment variable and any matching configuration entry. Stop the new writer, reconcile pending Relay deliveries and restore the previous executable or image. Reverting a binary cannot recover deleted mail. Restore the complete matching backup in isolation if needed. See [operations](https://github.com/soulteary/owlmail/blob/v0.16.0/docs/en/Operations.md).

## Install

Use the following commands once the tagged release workflow has made the
artifacts available.

```bash
docker pull ghcr.io/soulteary/owlmail:0.16.0
docker run --rm \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.16.0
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

Linux amd64 download, verification, and launch example:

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

Keep the extracted `owlmail-licenses/` directory with redistributed binaries.

```bash
cosign verify \
  --certificate-identity-regexp '^https://github.com/soulteary/owlmail/.github/workflows/release.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/soulteary/owlmail:0.16.0
```

## Published image and Podman health checks

The signed multi-platform image is `ghcr.io/soulteary/owlmail@sha256:47078ee5f1477100d3ae0790f0b321790938faf9566977064a47226ece419071`.

On Linux arm64 with Podman 5.8.3, the image configuration in GHCR included the health check, but Podman did not schedule it after pulling the image. If your container has no health status, set the same probe explicitly when creating it. This configuration reached `healthy` in the release test.

```bash
podman run --rm \
  --health-cmd '/app/owlmail healthcheck --container' \
  --health-interval 30s --health-timeout 3s \
  --health-start-period 5s --health-retries 3 \
  -p 127.0.0.1:1025:1025 -p 127.0.0.1:1080:1080 \
  ghcr.io/soulteary/owlmail@sha256:47078ee5f1477100d3ae0790f0b321790938faf9566977064a47226ece419071
```
