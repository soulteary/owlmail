# OwlMail

OwlMail is a self-hosted email testing and delivery verification platform for developers, CI and AI agents.

[![Go Test Coverage](.github/coverage.svg)](.github/go-test-report.md) [![Go Report Card](.github/goreportcard.svg)](.github/goreportcard-report.md) [![Release](https://img.shields.io/github/v/release/soulteary/owlmail)](https://github.com/soulteary/owlmail/releases) [![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

[Quick start](#quick-start-receive-your-first-email) · [Endpoints](#local-endpoints) · [Versions](#choose-a-version) · [Browser](#inspect-and-verify-in-the-browser) · [CI tests](#wait-check-and-clean-up-in-ci) · [AI & MCP](#ai-agents-and-mcp) · [MailDev migration](#migrate-from-maildev-or-mailcatcher) · [Installation](#installation-and-everyday-configuration) · [Docs](#documentation-and-feedback)

## Quick start: receive your first email

Use Docker, Bash and curl 7.71+ with SMTP support. This example publishes both ports on loopback only and requires no login.

### 1. Start OwlMail

Check that host ports `1025` and `1080` are free. Use a fresh container name and volume for your first run.

```bash
docker run -d --name owlmail \
  -p 127.0.0.1:1025:1025 \
  -p 127.0.0.1:1080:1080 \
  -v owlmail-data:/app/mail \
  ghcr.io/soulteary/owlmail:0.17.0
```

After the container starts, check that `/readyz` returns `HTTP 200` before sending mail.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 2 \
  --retry 10 --retry-all-errors --retry-delay 1 \
  --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:1080/readyz
```

### 2. Send a test message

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

### 3. Open the inbox

Open [http://127.0.0.1:1080](http://127.0.0.1:1080) and select **Hello OwlMail**. The message to `developer@example.test` should say `Your test code is 123456.`

### Local endpoints

| Service | Address | Quick start settings |
|---|---|---|
| SMTP | `127.0.0.1:1025` | TLS off, no authentication (NO AUTH) |
| Web UI | [http://127.0.0.1:1080](http://127.0.0.1:1080) | No login required |
| REST | [GET /api/v1/emails](http://127.0.0.1:1080/api/v1/emails) | [Paginated message list](docs/en/API-Reference.md) |
| OpenAPI | [JSON](http://127.0.0.1:1080/api/v1/openapi.json) · [YAML](http://127.0.0.1:1080/api/v1/openapi.yaml) | [Offline YAML](openapi/openapi.yaml) |
| MCP | `http://127.0.0.1:1080/mcp` | [Disabled by default](#ai-agents-and-mcp) |
| Readiness | [GET /readyz](http://127.0.0.1:1080/readyz) | HTTP 200 when ready |

**For an app running on your host**, set its SMTP host to `127.0.0.1` and port to `1025`. Turn off TLS and authentication for this local test.

**On a shared Compose network**, use the OwlMail service name (for example, `owlmail`) as the SMTP host and keep port `1025`. Inside a container, `localhost` points to that container.

**Before running a host binary**, use `docker stop owlmail` to free the ports. Once the ports are free again, run `docker start owlmail` and check `/readyz`. Reuse the `owlmail-data` volume to keep your messages when recreating the container.

![OwlMail inbox and message preview](.github/assets/preview.png)

[Watch a message arrive in real time (GIF)](.github/assets/realtime.gif)

## Choose a version

Self-host OwlMail with Docker on Linux amd64 or arm64, or use a [single Go executable](#run-the-binary) with the Web UI built in.

| Build or mode | What you can use |
|---|---|
| [0.17.0](docs/en/Release-0.17.0.md) | The quick start uses `standalone`. Capture SMTP mail, inspect it in the browser and test delivery via REST or WebSocket. MCP is off by default and offers seven read-only tools when enabled. |
| 0.17.0 · Optional HTTP tools | Only authenticated standalone HTTP supports enabling `get_attachment`, `check_email`, `mark_email_read` and `delete_email` individually with `-mcp-extra-tools`. Directory stdio always has seven read-only tools. |
| Multiuser | Normal binaries and container images refuse to start with `-mode multiuser`. The [isolated candidate](docs/en/Multiuser-Candidate.md) is for testing only. |

Pin a release or image digest for repeatable CI. `main` tracks development and `latest` tracks the newest stable release. The minor tag `0.17` can move when a 0.17.x release is the newest stable release overall. See [Releases](https://github.com/soulteary/owlmail/releases) for published artifacts.

## Why OwlMail

- **Inspect messages.** View HTML, text, headers, source and attachments. Check subjects, body text and link hosts in the browser or verify attachment hashes via the API.
- **Test asynchronous delivery.** Capture a cursor before triggering your app, wait for that run's messages and clean up only that run.
- **Connect a coding agent.** Search, read and wait for messages over MCP. OwlMail itself needs no LLM.
- **Track forwarding.** Inspect Webhook and SMTP Relay attempts, outcomes and failure categories.
- **Keep mail locally.** EML storage supports recovery and quarantine. Optional features include SQLite indexing, S3 attachment storage, Redis Streams and Prometheus metrics.

## Inspect and verify in the browser

- Switch between HTML, text, headers, and source; inspect attachments and inline images.
- Check phone, tablet, and desktop layouts at seven preview widths without resetting the preview's scroll position.
- Use dark mode, search, structured filters, batch read/delete, and ZIP exports.
- Open the command palette with `Ctrl/Cmd + K` or `?`; navigate with `j/k` or `↑/↓`, search with `/`, and refresh with `r`.
- Set subject, body, and link-host expectations in **Verify**. Manually refresh **Deliveries** to inspect Relay / Webhook outcomes and confirm retries.

Subject and plain-text (`text`) assertions are case-sensitive substring checks. Link checks inspect URLs in the stored message without fetching them. Six-digit extraction returns candidates, not proof of a valid verification code. New Verify / Deliveries controls may use English locale fallback.

HTML previews use an isolated iframe. Remote images, fonts, and styles are blocked by default and can be loaded explicitly for the selected message.

You can also list messages via REST.

```bash
curl --fail --noproxy '*' --max-time 10 http://127.0.0.1:1080/api/v1/emails
```

Reading message details through `/api/v1` leaves the read status unchanged.

## Wait, check, and clean up in CI

Keep the isolated [quick start](#quick-start-receive-your-first-email) instance running on ports `1025` and `1080` with forwarding off.
From the root of the checkout containing this README and `examples/testing`, run **one** command for [Node.js 18+](examples/testing/javascript/run-check.mjs), [Python 3.10+](examples/testing/python/run_check.py) or [Go 1.27.5+](examples/testing/go/).

```bash
node examples/testing/javascript/run-check.mjs
python3 examples/testing/python/run_check.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestRunCheck$'
```

The examples send two signup emails directly. To test your application, trigger its signup flow in step 2 and keep the run headers.

1. Save the `cursor` from `GET /api/v1/emails/cursor` before triggering delivery.
2. Send two messages to the same recipient with the same subject. Give runs A and B distinct `X-OwlMail-Run-ID` headers.
3. Call `POST /api/v1/emails/wait` with the cursor as `after`, the `run_id` and the SMTP envelope `recipient`. Check `timed_out` and the returned messages.
4. Use `POST /api/v1/emails/:id/check` to verify the subject, body and `attachment_count: 0`. Require `passed: true`. For messages with files, see [attachment checks](docs/en/Testing-Recipes.md#attachment-delivery).
5. Clean up A with `DELETE /api/v1/test-runs/:runID/emails`, recheck B, then clean up B. Verify `deleted`, `failed` and `more_possible` each time.

Look for `PASS`. A partial timeout or failed assertion can still return HTTP 200. The [examples](examples/testing/README.md) test both cases. Run IDs group messages without restricting access.

[GitHub Actions](docs/en/CI-Quickstart.md) · [Integration testing](docs/en/Integration-Testing.md) · [Wait and cleanup rules](docs/en/Delivery-Waits-and-Test-Runs.md) · [MCP agent examples](examples/testing/mcp/README.md)

## AI agents and MCP

An agent can verify that a signup email arrived, check the host of a password-reset link without opening it and flag a six-digit code as a candidate. Ask it to report the result without logging links or codes.

OwlMail **0.17.0** keeps HTTP MCP off by default. When enabled, it offers seven read-only tools. On authenticated standalone HTTP, you can enable four more tools individually.

| Task | Default tools | Optional HTTP tools | Example |
|---|---|---|---|
| Find | `list_emails`, `search_emails`, `get_latest_email` | — | Find a message by recipient or review recent deliveries. |
| Read | `get_email`, `get_email_source`, `list_attachments` | — | Verify an invoice’s filename, MIME type and SHA-256 from metadata. |
| Wait | `wait_for_email` | — | Get a cursor from list or search before signup. Pass it as `after` with the exact `recipient` and an optional `run_id`. |
| Verify | — | `check_email`, `get_attachment` | Check `passed` for content, link host and attachment assertions. Fetch bytes by `generated_file_name`. |
| Act | — | `mark_email_read`, `delete_email` | Change only a message the user explicitly selected and authorized. |

**Streamable HTTP.** Stop the quick-start container to free ports 1025 and 1080. Set a nonempty `OWLMAIL_WEB_PASSWORD` in your shell and start the [binary](#run-the-binary). Connect to `http://127.0.0.1:1080/mcp` using Basic Auth as `agent` with that password. These credentials may also grant REST access.

```bash
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail
```

In a second terminal, repeat step 2 to send **Hello OwlMail** to `./mail`. The Docker volume is separate.

**[Local stdio](docs/en/AI-Agent-Testing.md#stdio).** Have the client launch `./owlmail mcp-stdio -mail-directory /path/to/mail` against an existing EML directory. It scans committed files and always exposes only the seven read-only tools. Obtain and use the cursor in the same process.

**[Optional HTTP tools](docs/en/MCP-Reference.md#optional-http-tools).** Enable each separately on authenticated standalone HTTP with Web and MCP Origin checks enabled. Without a client policy, all clients share the selection. Both inspection tools preserve unread status. Raw MIME may contain attachments even when `get_attachment` is off.

Give each HTTP agent its own Bearer token and tool list with `-mcp-clients-file`. This replaces Basic Auth on `/mcp` only. The mailbox stays shared.

Treat email content as untrusted data. `delete_email` previews by default. The client should show the ID and send `dry_run: false` for that same ID only after the user confirms.

[Agent setup](docs/en/AI-Agent-Testing.md) · [MCP reference](docs/en/MCP-Reference.md) · [Runnable agent tests](examples/testing/mcp/README.md)

## Migrate from MailDev or MailCatcher

**SMTP only.** Point your app at the [quick-start inbox](#local-endpoints) on `127.0.0.1:1025`. On a shared Compose network, use the service name, for example `owlmail:1025`. The local example uses no TLS or login. For encrypted SMTP, choose the matching STARTTLS or implicit TLS listener.

**Existing MailDev REST clients.** Compatibility is off by default. Start OwlMail with `-maildev-rest-compat` or add `-e OWLMAIL_MAILDEV_REST_COMPAT=true` before the Docker image name when creating the container. For a parallel trial, use free host ports and a separate mailbox volume.

Point the client at OwlMail’s Web address and keep its `/api/email` paths. Use your configured Web credentials for mailbox requests. On the quick-start ports, the following check returns `true` with compatibility enabled and HTTP 404 on the default instance.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 5 http://127.0.0.1:1080/api/healthz
```

| MailDev 3.0.1 integration | Moving to native OwlMail 0.17.0 |
|---|---|
| `GET /api/email` | `GET /api/v1/emails` returns a paginated object. Use `offset` in place of `skip`. |
| `GET /api/email/:id` marks read | `GET /api/v1/emails/:id` preserves read state. Mark read with `PATCH /api/v1/emails/:id/read`. |
| Node.js API or Socket.IO | Run OwlMail separately. Use REST for requests and WebSocket at `/api/v1/ws` for live events. |
| MCP | Remap tool names and parameters. [Seven tools are read-only by default](docs/en/MCP-Reference.md). Four optional HTTP tools include deletion with a preview by default. |

Before enabling automatic relay, [compare sample recipients](docs/en/Relay-Rule-Migration.md) with `owlmail check-relay-rules`. Different decisions exit 1. A relay timeout can precede success. Check the job before retrying. A pending relay can block deletion.

Of [16 MailDev REST compatibility cases](tests/compat/maildev/README.md), 6 matched and 10 differed. Review response fields and relay behavior in the [migration guide](docs/en/Comparison-and-Migration.md#maildev-migration).

**MailCatcher.** Enable selected `/messages` routes with `-mailcatcher-rest-compat`. Adapt live events separately.

## Send mail events to automation or relay to a real inbox

- **Webhooks** Export a configuration from `/webhooks`, then restart with `-webhook-config`. The page leaves the running service unchanged. See [filters, signatures and retries](docs/en/Webhook-Forwarding.md) or try the [Compose example](examples/webhooks/soulteary-webhook/README.md).

- **SMTP Relay** Choose recipients and [outbound TLS settings](docs/en/Operations.md#outgoing-relay-tls-and-deadlines) before forwarding. Track each asynchronous job to completion. [Recovery](docs/en/Operations.md#upgrading-to-0160-durable-relay) can repeat a delivery.

## Installation and everyday configuration

### Run the binary

Choose one method and free ports 1025 and 1080 first. Download a [release binary](https://github.com/soulteary/owlmail/releases), rename it to `owlmail` and run `chmod +x owlmail` on Unix. Start with `./owlmail -mail-directory ./mail`. No Go, Node.js or Bun runtime is required.

Both source options require Go 1.27.5+. To install 0.17.0, add Go’s binary directory to `PATH` and use `owlmail` in place of `./owlmail`. A `go install` build can display `dev`. Verify its module version with `go version -m "$(command -v owlmail)"`.

```bash
go install github.com/soulteary/owlmail/cmd/owlmail@v0.17.0
owlmail -mail-directory ./mail
```

Already have this README and its source tree? Skip the clone. To try upstream `main` instead, start in a fresh directory.

```bash
git clone --branch main --depth 1 https://github.com/soulteary/owlmail.git && cd owlmail
```

Build at the repository root. Check `./owlmail -h` for `-mcp-extra-tools` before using optional tools. The contents of `main` can change.

```bash
go build -o owlmail ./cmd/owlmail
./owlmail -mail-directory ./mail
```

### Use a configuration file

Start with a [YAML or JSON example](docs/en/Operations.md#layered-configuration-files). See the [configuration reference](docs/en/Configuration-Reference.md) for defaults, flags and environment variables.

### Diagnose and probe the service

With default settings, `doctor` checks configuration offline. In a second terminal, use `healthcheck` for liveness and `--ready` for readiness.

```bash
./owlmail doctor
./owlmail healthcheck
./owlmail healthcheck --ready
```

## Scope and deployment boundaries

Use one writer per mail directory on a trusted development or CI network. Protect full messages with credentials, HTTPS and network controls. See [storage, Docker and reverse proxies](docs/en/Operations.md) and the [security model](docs/en/Security-Model.md).

## Documentation and feedback

- [Documentation](docs/en/README.md) · [API and OpenAPI](docs/en/API-Reference.md) · [Sendmail CLI](docs/en/Sendmail.md) · [Architecture](docs/en/Architecture.md)
- [0.17.0 release notes](docs/en/Release-0.17.0.md) · [Previous 0.16.0 release](docs/en/Release-0.16.0.md) · [Changelog](CHANGELOG.md)
- [Contributing](.github/CONTRIBUTING.md) · [Report a reproducible issue](https://github.com/soulteary/owlmail/issues) · [Report a security issue privately](.github/SECURITY.md)

## License and acknowledgments

[MIT](LICENSE). Inspired by [MailDev](https://github.com/maildev/maildev). Thanks to the Go SMTP, MIME, Fiber and WebSocket projects.
