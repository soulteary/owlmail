# OwlMail 0.17.0

OwlMail is a self-hosted email testing and delivery verification platform for developers, CI and AI agents.

## Changes since 0.16.0

- Give each HTTP MCP client a separate Bearer token and an explicit tool list with [`-mcp-clients-file`](https://github.com/soulteary/owlmail/blob/v0.17.0/docs/en/MCP-Reference.md). The [two-agent example](https://github.com/soulteary/owlmail/blob/v0.17.0/examples/testing/mcp/README.md) separates checking from marking a message as read. Clients still see one mailbox.
- Run [`owlmail check-relay-rules`](https://github.com/soulteary/owlmail/blob/v0.17.0/docs/en/Relay-Rule-Migration.md) offline before importing MailDev 3.0.1 automatic relay rules. It compares explicit recipient samples and reports both newly allowed and newly blocked deliveries. A matching sample does not cover other addresses.
- See the updated [MailDev comparison](https://github.com/soulteary/owlmail/blob/v0.17.0/docs/en/Comparison-and-Migration.md). A compatibility relay timeout can precede successful delivery. Follow the job location before retrying. A protected source may return 409 on single-message deletion.
- The standalone release workflow checks the image's built-in health probe on native Linux amd64 and arm64 runners before assigning image tags to the tested digest. The [P03 private staging template](https://github.com/soulteary/owlmail/blob/v0.17.0/scripts/release/p03/release.yml) remains inactive.
- Normal builds continue to reject `-mode multiuser`. The SIM-01 rehearsals grant no deployment or release authority.

## Upgrade compatibility and rollback

Stop the writer and back up the complete mail directory, hidden state, configuration and any client policy. Existing standalone configurations keep their behavior. HTTP MCP remains disabled by default. Directory stdio stays read-only. Existing automatic relay rules keep OwlMail semantics.

To use independent credentials, set both Web credentials, keep both Origin checks enabled and configure the policy before starting the instance. Grant any optional tool at the instance level with `-mcp-extra-tools` and then to the intended client. Use TLS for remote connections. Check each client's `tools/list`. Bearer authentication replaces Basic on the MCP route only. Keep clients that require separate mail contents in separate instances.

Before reverting to 0.16.0, stop the writer and reconcile outstanding relay jobs. Disable HTTP MCP until you have reviewed shared access. Remove `-mcp-clients-file`, `OWLMAIL_MCP_CLIENTS_FILE` and any equivalent configuration key. Older versions cannot enforce these per-client limits. Restore the earlier binary and matching configuration. Restore a complete backup in isolation if needed. Changing credentials cannot recover deleted mail.

For messages without a `Date` header the API timestamp can change after reopening the mailbox, as in 0.16.0. Use the message ID and a content digest to compare restored mail.

## Install

Run the standalone server with SMTP and the web interface bound to localhost.

```bash
docker pull ghcr.io/soulteary/owlmail:0.17.0
docker run --rm \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.0
```

## Published image and native health checks

For repeatable deployments, replace the tag with an immutable reference in the form `ghcr.io/soulteary/owlmail@sha256:<digest>`. Pull the signed multi-platform image for 0.17.0 by digest.

```bash
docker pull ghcr.io/soulteary/owlmail@sha256:c3fd8d16c8e3c543c28e2ceb5cd3c5358009e7a845cccd856ffd1ef38b5f2597
```

Docker reported `healthy` on native [Linux amd64](https://github.com/soulteary/owlmail/actions/runs/52150633059/job/161265476179) and [Linux arm64](https://github.com/soulteary/owlmail/actions/runs/52150633059/job/161265476188) runners using the image's own health check. Both ran `/app/owlmail` as PID 1, passed the liveness and readiness checks, and reported version `0.17.0` at [`1e75d3d699b5`](https://github.com/soulteary/owlmail/commit/1e75d3d699b508580810fa4a2838c705b22647f7).

### Podman on Linux arm64

In our Podman 5.8.3 test, the image in GHCR included the health check, but the container did not inherit it. The built-in probe commands, SMTP delivery, API retrieval and deletion all passed. If no health status appears, set the probe explicitly when creating the container. These settings produced `healthy` with exit code 0. This example removes the test inbox when the container stops.

```bash
podman run --rm \
  --health-cmd '/app/owlmail healthcheck --container' \
  --health-interval 30s --health-timeout 3s \
  --health-start-period 5s --health-retries 3 \
  -p 127.0.0.1:1025:1025 -p 127.0.0.1:1080:1080 \
  ghcr.io/soulteary/owlmail@sha256:c3fd8d16c8e3c543c28e2ceb5cd3c5358009e7a845cccd856ffd1ef38b5f2597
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

Keep the extracted `owlmail-licenses/` directory with redistributed binaries.

```bash
cosign verify \
  --certificate-identity-regexp '^https://github.com/soulteary/owlmail/.github/workflows/release.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  ghcr.io/soulteary/owlmail:0.17.0
```
