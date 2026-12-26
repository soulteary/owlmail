# OwlMail × MailDev × MailCatcher × Mailpit — feature, API and migration guide

For a Node test that starts and stops its own inbox, use [MailDev's Node API](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/docs/api.md#L115-L164).
For concurrent jobs sharing an inbox, [OwlMail's cursor and run ID](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Delivery-Waits-and-Test-Runs.md)
let a test wait for its own message and remove just that run. [MailCatcher](https://github.com/sj26/mailcatcher/blob/43e488e2a5692532c131a87d5bd16a973ee8db56/README.md)
fits a Ruby workflow using `catchmail`. [Mailpit](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/README.md) offers POP3, tags
and HTML compatibility checks.

## Source snapshots

The dates below are review dates. This update compares the [OwlMail release](https://github.com/soulteary/owlmail/releases/tag/v0.15.6)
and the [MailDev release](https://github.com/maildev/maildev/releases/tag/maildev%403.0.1). The other columns retain their September reviews.
Each link opens the exact source used in the [baseline manifest](../comparison-baselines.json).

- [OwlMail 0.15.6](https://github.com/soulteary/owlmail/tree/2701dd8c19bf2771d33e14cdb8fc15f62b465beb) · 2026-12-26
- [MailDev 3.0.1](https://github.com/maildev/maildev/tree/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a) · 2026-12-26
- [MailCatcher main 0.11.0](https://github.com/sj26/mailcatcher/tree/43e488e2a5692532c131a87d5bd16a973ee8db56) · 2026-09-03
- [Mailpit v1.31.1 + 3](https://github.com/axllent/mailpit/tree/0bbbb233db56b185035ec3d1730228506dbb8f04) · 2026-09-12

**After the release.** MailDev [1be8e7f](https://github.com/maildev/maildev/commit/1be8e7f7c5c49c6324e3505aeedf66636a7aa500) fixed CLI handling of
`MAILDEV_INCOMING_CERT` and `MAILDEV_INCOMING_KEY` on `main`. The
[3.0.1 environment mapping](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/cli/src/config/env.ts) lacks those entries.
Use `--incoming-cert` and `--incoming-key` with 3.0.1.

**Earlier snapshots.** MailCatcher's [version file](https://github.com/sj26/mailcatcher/blob/43e488e2a5692532c131a87d5bd16a973ee8db56/lib/mail_catcher/version.rb)
declares 0.11.0. The previous guide mislabeled this commit as 0.11.2.
The snapshot was ahead of [v0.10.0](https://github.com/sj26/mailcatcher/releases/tag/v0.10.0).
Mailpit was three commits (`56d501b`, `39351ee`, `0bbbb23`) past
[v1.31.1](https://github.com/axllent/mailpit/tree/17a70ba7a87dc96c04646a59493389ec17af5cfb).
The dates and SHAs describe those checkouts only. No comparative load test was run.

## Feature comparison

| Capability | OwlMail 0.15.6 | MailDev 3.0.1 | MailCatcher main 0.11.0 | Mailpit v1.31.1 + 3 |
|---|---|---|---|---|
| Runtime | Go binary with embedded Web assets | Node.js (20.19+ in 20.x, 22.12+ in 22.x, or ≥24), TypeScript and React | Ruby 3.3+, EventMachine/Sinatra | Go single binary with embedded Vue 3 and Bootstrap 5 assets |
| Typical use | Run-scoped delivery waits, assertions and cleanup | In-process Node tests and interactive inspection | Minimal Ruby/sendmail workflow | Breadth of built-in message inspection and checking in one binary |
| Configuration | Flat YAML/JSON, environment aliases and CLI | JS/TS or JSON files, environment and CLI | Command-line configuration | CLI flags and `MP_*` environment variables. YAML files only for relay, forwarding, and tag rules |
| SMTP capture | SMTP with optional STARTTLS and a separate SMTPS port | Plain SMTP by default, optional implicit TLS on the listener | Intentionally simple SMTP server | SMTP with optional STARTTLS, a required-STARTTLS mode, and a required SSL/TLS mode |
| Message size | 100 MiB by default, configured in MiB | 50 MiB by default, configured in bytes | No equivalent documented control | Configurable `--max-message-size`. 50 MiB default (the flag help says MB, the code multiplies by 1024×1024), `0` unlimited, and it also caps the `/api/v1/send` body |
| DATA concurrency | 8 per process by default, 0 for unlimited | No documented equivalent process-wide DATA limiter | No equivalent documented limiter | No equivalent process-wide limiter found in the reviewed source. `--smtp-max-recipients` bounds recipients per message at 100 |
| Persistence | Atomic EML commit, recovery, quarantine and optional SQLite index | Optional EML and attachment directory with startup restore | SQLite in-memory database | One SQLite database holding zstd-compressed raw messages. Without `--database` the file is temporary and deleted on exit |
| Retention | Age, message count and local disk usage | Message count via `--max-emails` | Maximum message count | Message count (500 default) and message age. No local-disk limit |
| Attachments | Local or S3 storage for decoded files | Local files | Stored with the in-memory message database | Parsed on demand from the stored raw message, with an image thumbnail route. No remote object store |
| REST API | `/api/v1`, historical routes and opt-in compatibility endpoints | `/api` | `/messages` | `/api/v1` routes with a generated `swagger.json` and an embedded Swagger UI. No MailDev or MailCatcher facade |
| Live updates | Standard WebSocket at `/api/v1/ws` | Socket.IO | WebSocket with polling fallback | Native RFC 6455 WebSocket at `/api/events` |
| UI | Responsive previews, Verify, Deliveries and ZIP export | React with responsive preview, headers and source | Simple HTML/plain/source UI with keyboard navigation | Vue/Bootstrap UI with search filters, tagging, a dark theme, mobile preview, HTML compatibility, link and SpamAssassin checks, and HTML screenshots. No translation layer found in the reviewed source |
| MCP | 7 read-only tools, including a delivery wait | 5 tools, including deletion and attachment download | No built-in MCP | No built-in MCP |
| Webhooks | Filters, templates, HMAC, retries, local outbox and optional Redis Streams | Application-managed handlers via Node or Socket.IO | No built-in generic webhook pipeline | One `--webhook-url` receives a JSON POST per new message, rate limited and optionally delayed. No filters, signing, retry, or durable outbox |
| Relay | Manual and automatic SMTP share a recoverable job service | Manual and automatic SMTP | No comparable outgoing relay workflow | Synchronous release through `POST /api/v1/message/{ID}/release` with allow and block recipient patterns, plus auto-relay and a separate forwarding configuration |
| sendmail analogue | `owlmail sendmail` | No bundled equivalent documented | `catchmail` | `mailpit sendmail` plus a standalone sendmail binary built from the same tree |
| Observability | Liveness, readiness, optional Prometheus metrics and JSON logging | Health endpoint and application logs | Basic application logging | `livez` and `readyz` endpoints, a `mailpit readyz` CLI probe that can wait for readiness, and optional Prometheus metrics on the Web listener or a separate port |
| Embedding | Go packages under `internal/` | Public Node API | Primarily a standalone Ruby command | No documented embedding surface. Storage, SMTP, and POP3 live under `internal/` |
| Base path | Web, API, WebSocket and MCP | Configurable base pathname | Yes through http-path | Yes through `--webroot` |
| Authentication | Web Basic Auth and SMTP AUTH, optionally requiring TLS for AUTH | Web and incoming SMTP credentials | Intended for trusted development use | Separate htpasswd files for Web/API, SMTP, POP3, and the Send API. Optional UI TLS. An accept-any SMTP mode |
| Multi-instance mailbox | One writable process per mailbox | No documented shared mailbox | No | `--tenant-id` prefixes every table and an `http(s)` database value is opened with the rqlite driver, so instances can share one database. Concurrent-writer behavior was not verified here |

Sources for runtime, limits and supported workflows include the [OwlMail architecture](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Architecture.md),
[configuration](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/config/config.go), [operations guide](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Operations.md),
[MailDev CLI package](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/cli/package.json#L48-L50), [defaults](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/cli/src/config/defaults.ts),
[MailDev guide](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/README.md), [MailCatcher package](https://github.com/sj26/mailcatcher/blob/43e488e2a5692532c131a87d5bd16a973ee8db56/mailcatcher.gemspec), [Mailpit flags](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/cmd/root.go)
and [Mailpit defaults](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/config/config.go).

### Message checks and storage

- [OwlMail Verify](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Email-Verification-UI.md) checks subject and text
  substrings and allowed HTTP(S) link hosts **without fetching the URLs**.
  The [REST checker](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/emailcheck/check.go#L28-L98) also supports
  attachment count, filename, type, size limit, SHA-256 and regex extraction.
  [Mailpit](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/README.md) includes HTML compatibility scoring, link checks,
  optional SpamAssassin checks, POP3, tags, SMTP Chaos and a JSON send API.
  OwlMail's [fault receiver](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Fault-Injection.md) exercises outgoing
  Relay and Webhook failures in tests. The example is available in the source tree.
- The MailDev and OwlMail host CLIs default to temporary storage. Configure a dedicated mail
  directory for restart recovery. [MailDev](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/cli/src/server/orchestrator.ts#L116-L142)
  restores persisted messages. [OwlMail](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Operations.md#L61-L119) commits
  attachments before the final EML marker and quarantines damaged files.
  SQLite is a rebuildable index. With S3 enabled, EML, metadata and delivery
  state still need local storage. Keep backups and validate imports on a copy.
  Never share a writable directory across the two servers.
- [MailCatcher](https://github.com/sj26/mailcatcher/blob/43e488e2a5692532c131a87d5bd16a973ee8db56/lib/mail_catcher/mail.rb#L11) keeps mail in memory. [Mailpit](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/config/config.go)
  uses a temporary database unless configured with `--database`. Its tenant prefix
  and rqlite options were reviewed without concurrent-writer tests.
- [OwlMail's release binary](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/config/mode.go#L71-L81) rejects
  `multiuser` startup. A run ID filters messages inside a trusted inbox.
  It grants no per-user access control. The MCP and mailbox capabilities here
  cover standalone 0.15.6 only. Optional write tools and multiuser access are
  outside this release.

### Browser and network configuration

[Mailpit's `--allowed-hosts`](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/server/cors.go) filters `Host` on wrapped routes.
Its [probe routes](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/server/server.go#L75-L76) are outside that middleware.
[OwlMail's Web policy](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_web_origin.go#L56-L135) checks browser
`Origin` against the request's own origin, listener origins and
`-web-allowed-origins`. [MCP](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_mcp_origin.go) has its own
`-mcp-allowed-origins`. Clients may omit `Origin`. Restrict network access
and configure authentication on shared instances.

## API and live events

| Workflow | MailDev | OwlMail | MailCatcher | Mailpit |
|---|---|---|---|---|
| List | `GET /api/email` | `GET /api/v1/emails` | `GET /messages` | `GET /api/v1/messages` |
| Summary | `GET /api/email/summary` | `GET /api/v1/emails/preview` | No documented summary API | Included in list |
| Detail | `GET /api/email/:id` marks read | `GET /api/v1/emails/:id` preserves read state | `GET /messages/:id.json` | `GET /api/v1/message/{ID}` marks read and accepts `latest` |
| HTML and source | `/api/email/:id/html` and `/source` suffix | `/api/v1/emails/:id/html` and `/source` suffix | `/messages/:id.html`, `.plain` and `.source` | `/view/{ID}.html` and `/api/v1/message/{ID}/raw` |
| Attachment | `/api/email/:id/attachment/:filename` | `/api/v1/emails/:id/attachments/:filename` | `/messages/:id/parts/:cid` | `/api/v1/message/{ID}/part/{PartID}` |
| Live events | Socket.IO | `/api/v1/ws` WebSocket | WebSocket or polling | `/api/events` WebSocket |
| Embedding | Node `MailDev` class | No public Go API | Standalone | Standalone |

The table uses native paths. See [MailDev REST](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/docs/rest.md), [OwlMail routes](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api.go#L359-L421),
[MailCatcher](https://github.com/sj26/mailcatcher/blob/43e488e2a5692532c131a87d5bd16a973ee8db56/lib/mail_catcher/web/application.rb#L54-L153) and [Mailpit routes](https://github.com/axllent/mailpit/blob/0bbbb233db56b185035ec3d1730228506dbb8f04/server/server.go).
OwlMail's opt-in [MailCatcher facade](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_mailcatcher_compat.go)
implements a subset of `/messages`. Adapt live events separately.
**There is no Mailpit facade.** Replace its message, part and event paths
even though both native REST APIs start with `/api/v1`.

### MailDev migration

Start with a fresh test inbox. Run this command in one terminal using the
[published image](https://github.com/soulteary/owlmail/releases/tag/v0.15.6) and query the APIs in a second terminal.

```sh
docker run --rm -p 127.0.0.1:1025:1025 -p 127.0.0.1:1080:1080 \
  -e OWLMAIL_MAILDEV_REST_COMPAT=true ghcr.io/soulteary/owlmail:0.15.6
```

```sh
curl --fail http://127.0.0.1:1080/api/email/summary
curl --fail http://127.0.0.1:1080/api/v1/emails/preview
```

**16 routes exercised.** Static route coverage compares the method/path pairs in
[MailDev registrations](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/api/src/server.ts#L260-L605)
and [OwlMail's facade](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_maildev_compat.go#L21-L43).
This counts both relay destinations and excludes MCP, live events, assets
and implicit framework methods. Enable the facade with `-maildev-rest-compat`
or the environment variable above. All 16 returned HTTP 404 with it disabled.

**6 matched, 10 differed** in the [paired release tests](../../tests/compat/maildev/README.md)
on 2026-12-26. The result compares MailDev and OwlMail's compatibility endpoint
using the same inputs. Differences include header formatting and read or deletion
side effects. The native column is a migration reference. Review the
[recorded responses](../../tests/compat/maildev/expected.json) before switching.

| MailDev and OwlMail facade | Native OwlMail | Sample result | Migration check |
|---|---|---|---|
| `GET /api/email` | `GET /api/v1/emails` | Known difference | Full array → paginated object. Use `offset` instead of `skip`. Default page size is 50. |
| `GET /api/email/summary` | `GET /api/v1/emails/preview` | Known difference | `items` → `previews`. Check search and ordering. |
| `GET /api/email/:id` | `GET /api/v1/emails/:id` | Known difference | Native detail leaves read state unchanged. Use `PATCH /api/v1/emails/:id/read`. |
| `GET /api/email/:id/html` | `GET /api/v1/emails/:id/html` | Known difference | Verify CID rendering. |
| `GET /api/email/:id/source` | `GET /api/v1/emails/:id/source` | Known difference | Compare raw source. |
| `GET /api/email/:id/download` | `GET /api/v1/emails/:id/raw` | Match | Download EML. |
| `GET /api/email/:id/attachment/:filename` | `GET /api/v1/emails/:id/attachments/:filename` | Match | Use the generated filename. Check duplicate names. |
| `DELETE /api/email/:id` | `DELETE /api/v1/emails/:id` | Known difference | A pending relay can block deletion with HTTP 409. |
| `POST /api/email/delete` | `DELETE /api/v1/emails/batch` | Match | Change the verb and check result fields. |
| `DELETE /api/email/all` | `DELETE /api/v1/emails` | Match | Use run-scoped cleanup in shared tests. |
| `PATCH /api/email/read-all` | `PATCH /api/v1/emails/read` | Match | Check the count field. |
| `POST /api/email/:id/relay` | `POST /api/v1/emails/:id/actions/relay` | Known difference | Follow the native 202 job. |
| `POST /api/email/:id/relay/:relayTo` | `POST /api/v1/emails/:id/actions/relay/:relayTo` | Known difference | Check the explicit recipient and the job. |
| `GET /api/config` | `GET /api/v1/settings` | Known difference | Compare fields. |
| `GET /api/healthz` | `GET /api/v1/health` | Match | Use `/api/v1/ready` for readiness. |
| `GET /api/reloadMailsFromDirectory` | `POST /api/v1/emails/reload` | Known difference | Switch from GET to POST. |

The downloaded EML and source matched the input byte for byte. MailDev omitted
the source Content-Type, while OwlMail returned `application/octet-stream`.
MailDev embedded the CID image as a data URL. OwlMail linked to the attachment.
For the custom SMTP listener, MailDev reported 1025 and OwlMail returned the bound
port. A bare EML imported from disk was read in MailDev and unread in OwlMail,
including after restart.

In both relay variants, the receiver held its DATA response for 32 seconds.
MailDev waited and returned success. OwlMail's facade timed out with HTTP 500,
then its job succeeded. During an in-flight relay, deleting the message returned
200 in MailDev and 409 in OwlMail. After an override relay, MailDev's in-memory
`to` changed to the destination. OwlMail kept the original `to`.
See the [relay observations](../../tests/compat/maildev/README.md#observed-differences).

[MailDev](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/api/src/server.ts#L625-L654) emits `newMail` summaries and
`deleteMail` over Socket.IO, plus [`readMail` on first detail read](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/api/src/server.ts#L347-L367).
Use [OwlMail WebSocket](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/API-Reference.md#L436-L468) messages with JSON
`type` values `new` and `delete`. Its [`/socket.io` alias](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api.go#L537-L538)
also speaks standard WebSocket. Replace the Socket.IO client and any in-process Node wiring.

### Parallel tests and agents

When two jobs send the same subject to the same address, a latest-mail query
can pick the wrong job. In MailDev, [start one instance per worker](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/docs/api.md#L115-L164)
with OS-assigned ports and subscribe to `new` before triggering the application.
OwlMail also supports [dynamic ports](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Operations.md#L916-L930).
For a shared test instance, use the [run-scoped API](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Delivery-Waits-and-Test-Runs.md).

1. Save `GET /api/v1/emails/cursor` before triggering mail with a unique `X-OwlMail-Run-ID`.
2. Call `POST /api/v1/emails/wait` with `after`, `run_id` and the exact envelope
   `recipient`. HTTP 200 can mean `timed_out: true`. Cursors expire on restart.
3. Call `POST /api/v1/emails/:id/check` and inspect `passed`.
4. Use `DELETE /api/v1/test-runs/:runID/emails` and check `failed` and
   `more_possible`. The [two-run regression](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_delivery_wait_test.go#L18-L61)
   verifies that cleaning one run preserves the other.

MailDev and OwlMail expose optional Streamable HTTP and stdio MCP. Update the client
tool names, arguments and permissions when switching.

- [MailDev tools](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/mcp/src/handlers.ts#L223-L325) include
  `maildev_search_emails`, `maildev_get_email`, `maildev_get_latest_email`,
  `maildev_delete_email` and `maildev_get_attachment`. Its [stdio process](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/mcp/src/server.ts#L38-L53)
  calls REST. [`monitor-email-delivery`](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/docs/mcp.md#L203-L211) is a prompt.
- [OwlMail MCP](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/MCP-Reference.md) is off by default. HTTP serves
  `<base-pathname>/mcp` on the Web listener. `owlmail mcp-stdio -mail-directory DIR`
  scans committed EML files. Both expose `list_emails`, `search_emails`,
  `get_email`, `get_email_source`, `list_attachments`, `get_latest_email` and
  `wait_for_email`. The source may contain encoded attachments. There is no
  dedicated decoded download, deletion, read-state mutation or relay tool.
  Use REST for cleanup.

**Changes in 0.16.0 since the 0.15.6 comparison.** OwlMail's standalone HTTP
[tool list](MCP-Reference.md) can add `get_attachment`, `check_email`,
`mark_email_read` and `delete_email` individually. When migrating a MailDev
client, select the generated filename and verify the returned attachment digest.
Show the deletion preview and confirm the ID before sending `dry_run: false`.
The default seven tools and directory stdio remain read-only. Test-run cleanup
still uses REST.

### Configuration and outbound delivery

[Mapped aliases](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/config/config.go#L68-L146) follow this precedence
from highest to lowest. CLI flags override `MAILDEV_*`, then `OWLMAIL_*`,
configuration files and defaults. Remove duplicate legacy variables.

| MailDev CLI | OwlMail | Check |
|---|---|---|
| SMTP `[::]:1025`, Web `0.0.0.0:1080` | Host listeners use `localhost` on the same ports | The [container](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/Dockerfile#L68-L80) uses `0.0.0.0` and `/app/mail`. Mount a volume for persistence. |
| `--incoming-secure` | `-tls` and `-smtps-port` | MailDev uses implicit TLS on its listener. OwlMail enables STARTTLS on SMTP plus SMTPS on 465. Set `-smtps-port 0` to disable the second listener. |
| `MAILDEV_MAX_MESSAGE_SIZE=52428800` | `OWLMAIL_SMTP_MAX_MESSAGE_MB=50` | Convert bytes to positive MiB. |
| `MAILDEV_MAX_EMAILS=1000` | `OWLMAIL_MAIL_MAX_MESSAGES=1000` | Check retention before importing. |
| `MAILDEV_MCP=true` | `OWLMAIL_MCP_ENABLED=true` | Both serve `/mcp` by default when enabled. Reconfigure tool calls. |
| `MAILDEV_AUTO_RELAY=qa@example.test` | `OWLMAIL_AUTO_RELAY=true` and `OWLMAIL_AUTO_RELAY_ADDR=qa@example.test` | Split the switch and destination. |
| Port 25, opportunistic STARTTLS | Port 587, `plain` by default | Set `OWLMAIL_OUTGOING_PORT` and `OWLMAIL_OUTGOING_TLS_MODE` explicitly. Credentials require `starttls` or `smtps`. Remove stale `MAILDEV_OUTGOING_SECURE`. |

See [MailDev SMTP](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/smtp/src/server.ts#L520-L558), [relay defaults](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/cli/src/server/orchestrator.ts#L300-L341),
[STARTTLS](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/README.md#L177-L185), [OwlMail listeners](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Operations.md#L654-L662),
[transport precedence](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/config/config.go#L208-L228) and [credential checks](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/outgoing/smtp.go#L47-L92).

**Recheck actual recipients before enabling forwarding.** With automatic relay
using original envelope recipients and no override, [MailDev](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/smtp/src/relay.ts#L272-L297)
allows unmatched addresses and honors the last matching rule in file order.
OwlMail [groups the rules](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/cmd/owlmail/main.go#L1396-L1429) and [applies deny before allow](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/outgoing/outgoing.go#L228-L296).
An allow list changes the default to deny. A [local SMTP receiver](../../tests/compat/maildev/expected.json) confirmed both outcomes below.
Each test also delivered a control message allowed by both implementations.

| Rules in file order | Envelope recipient | MailDev | OwlMail |
|---|---|---|---|
| `allow *` then `deny *@example.test` | `qa@example.test` | Deny | Allow |
| Only `allow qa@example.test` | `other@example.test` | Allow | Deny |

[MailDev](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/packages/smtp/src/server.ts#L791-L808) awaits the automatic relay
attempt before emitting `new`. [OwlMail](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Relay-Recovery.md) records
the intent and delivers in the background. Its native API returns 202 and a
job URL. The [compatibility handler](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/internal/api/api_maildev_compat.go#L303-L324)
waits up to 30 seconds for the same job and returns `true` on success. Check
the job before retrying. Recovery may repeat delivery, and SMTP acceptance
alone cannot establish final inbox placement.

[Webhook delivery](https://github.com/soulteary/owlmail/blob/2701dd8c19bf2771d33e14cdb8fc15f62b465beb/docs/en/Webhook-Forwarding.md#L145-L166) has its own retry
policy. For restart-safe handoff use persistent mail storage and persisted
Redis Streams. Deduplicate by `X-OwlMail-Delivery-ID`. The local outbox alone
cannot recover every event already handed to the in-memory queue.
