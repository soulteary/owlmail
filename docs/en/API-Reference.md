# OwlMail API Reference

This reference describes the HTTP and WebSocket API implemented by the current
OwlMail source tree. For new integrations, prefer the versioned `/api/v1`
routes. The unversioned routes remain available for existing OwlMail clients and
for common MailDev-style workflows, but they are not a promise of exact MailDev
protocol compatibility.

**Version scope:** this page describes OwlMail **0.17.1**, including cursor waits, test-run selectors, email checks, delivery history, and manual retries. These additions are absent from the original `v0.10.1`; users of that release should use the
[tagged 0.10.1 API reference](https://github.com/soulteary/owlmail/blob/v0.10.1/docs/en/API-Reference.md).

## Base URL and authentication

The default base URL is `http://localhost:1080`. JSON is used unless an endpoint
explicitly returns HTML, plain text, an attachment, an EML file, or a ZIP file.

Configure HTTP Basic Auth with `-web-user` / `OWLMAIL_WEB_USER` and
`-web-password` / `OWLMAIL_WEB_PASSWORD`. It is disabled when neither web
credential is configured. The effective behavior for partial credentials is:

| Configuration | Effective credentials |
|---|---|
| neither value | authentication disabled |
| username only | that username plus a generated 32-character password printed once to stderr |
| password only | username `admin` plus the configured password |
| both values | the configured username and password |

A generated password changes whenever OwlMail restarts. Configure both values
for stable credentials. Startup fails if that generated password cannot be
written to stderr, because no recoverable credential would remain. The health
endpoints remain unauthenticated. Use HTTPS outside a trusted local development
machine.

```bash
curl -u admin:secret http://localhost:1080/api/v1/emails
```

### Browser origin validation

By default, OwlMail checks the `Origin` header whenever a request includes it,
even if Basic Auth is disabled. A browser on the same machine can reach a
loopback listener, so keep origin checks enabled even for local development.

An `Origin` is accepted when it matches the request's own origin, one of the
listener's origins (the configured Web host and the loopback names at the Web
port, plus `-web-external-url` when set), or an entry in
`-web-allowed-origins` / `OWLMAIL_WEB_ALLOWED_ORIGINS`. Anything else is
answered with a plain-text `403` before any handler runs, including on the
otherwise unauthenticated health endpoints.

Requests without an `Origin` header are accepted unchanged. `curl`, HTTP
libraries, CI scripts, and server-to-server callers usually omit it, but a
client can supply it explicitly and will then be subject to the same validation.

A named origin is answered with `Access-Control-Allow-Origin` echoing that exact
origin and `Access-Control-Allow-Credentials: true`, and its preflight is
answered with `204`, so an allowed browser client can read the response and
authenticate. Every response carries `Vary: Origin`.

`-web-allowed-origins '*'` turns the check off and restores the wildcard CORS
policy unauthenticated deployments used to serve; it cannot be combined with a
named origin, so a typo cannot silently widen a narrow list. Under the opt-out
the response carries the uncredentialed `Access-Control-Allow-Origin: *` rather
than an echo of the caller.

`/mcp` has its own `-mcp-allowed-origins` list. When you enable any
[optional HTTP tool](./MCP-Reference.md#optional-http-tools) or configure
`-mcp-clients-file`, OwlMail rejects
`*` in either origin list at startup.

## OpenAPI 3.1 contract

The canonical, version-controlled contract is available as
[JSON](../../openapi/openapi.json) and [YAML](../../openapi/openapi.yaml).
The running server exposes the same read-only documents:

```bash
curl -u admin:secret http://localhost:1080/api/v1/openapi.json
curl -u admin:secret http://localhost:1080/api/v1/openapi.yaml
```

These contract endpoints follow the normal Basic Auth and browser origin
policy. Only `/api/v1/health` and `/api/v1/ready` are public within the
versioned API. With `-base-pathname=/owlmail`, use
`/owlmail/api/v1/openapi.json`; the returned `servers[0].url` is likewise
`/owlmail/api/v1`.

The contract covers only OwlMail's native `/api/v1` behavior. The unversioned
MailDev-style compatibility routes are intentionally excluded. CI parses both
serializations, checks that they are semantically equivalent, resolves every
local `$ref`, and compares every registered versioned method/path with the
contract so route additions and removals cannot silently drift.

## Common conventions

- Email IDs are eight-character random strings by default. New messages use
  UUIDs when `-use-uuid-for-email-id` is enabled; both formats can be queried.
- `GET /api/v1/emails/:id` and `GET /email/:id` do **not** mark an email as
  read. Use the corresponding `PATCH` route explicitly.
- When the optional MailDev REST facade is enabled, only
  `GET /api/email/:id` reproduces MailDev's read-on-fetch side effect.
- Collection and preview endpoints default to `limit=50` and `offset=0`. The
  maximum limit is 1000; invalid values return `400`.
- Timestamps are JSON-encoded Go `time.Time` values in RFC 3339 form.
- Successful mutations usually return `code`, `message`, and optional `data`.
  Handler-level API errors return an HTTP error status plus `code`, `error`,
  and `message`. Basic Auth and the browser origin guard reject requests with
  plain-text `401` or `403` responses before an API handler runs. The origin
  check runs before Basic Auth, so `403` does not imply that authentication
  succeeded.

Example collection response:

```json
{
  "total": 1,
  "limit": 50,
  "offset": 0,
  "emails": [
    {
      "id": "aB3dEfGh",
      "time": "2026-08-29T12:00:00Z",
      "read": false,
      "subject": "Welcome",
      "from": [{ "Address": "sender@example.com", "Name": "Sender" }],
      "to": [{ "Address": "recipient@example.com", "Name": "" }]
    }
  ]
}
```

Example error:

```json
{
  "code": "EMAIL_NOT_FOUND",
  "error": "EMAIL_NOT_FOUND",
  "message": "Email not found"
}
```

## Filtering, pagination, and export

`GET /api/v1/emails`, `GET /email`, and both preview routes accept:

| Query | Meaning |
|---|---|
| `limit` | page size, default 50, maximum 1000 |
| `offset` | zero-based number of matching records to skip |
| `q` | case-insensitive substring search in subject, text, and HTML |
| `from` | case-insensitive substring search in sender address or name |
| `to` | case-insensitive substring search in recipient address or name |
| `dateFrom` | inclusive lower date boundary in `YYYY-MM-DD` form |
| `dateTo` | inclusive upper date boundary in `YYYY-MM-DD` form |
| `read` | `true` or `false` |
| `sortBy` | `time`, `subject`, `from`, `size`, or `store`; time descending is the default when omitted |
| `sortOrder` | `asc` or `desc` |

Malformed, negative, out-of-range, or unknown query values return `400`
instead of being silently replaced by defaults.

Export routes accept the same filters. `ids=id1,id2` takes precedence and
exports only the listed IDs.

The compact `preview` string is truncated after 200 UTF-8 bytes, rather than
200 characters, and receives `...` when truncated.

## Versioned API

### Email collection

| Method and path | Purpose |
|---|---|
| `GET /api/v1/emails` | list full email objects with pagination |
| `GET /api/v1/emails/stats` | return total, unread, read, and per-date counts |
| `GET /api/v1/emails/preview` | list compact previews with pagination |
| `GET /api/v1/emails/export` | download matching messages as a ZIP of EML files |
| `DELETE /api/v1/emails` | delete every stored message |
| `PATCH /api/v1/emails/read` | mark every message as read |
| `DELETE /api/v1/emails/batch` | delete the IDs in a JSON request body |
| `PATCH /api/v1/emails/batch/read` | mark the IDs in a JSON request body as read |
| `POST /api/v1/emails/reload` | reload EML files from the configured mail directory |

Both batch routes accept:

```json
{ "ids": ["aB3dEfGh", "550e8400-e29b-41d4-a716-446655440000"] }
```

A batch is limited to 1000 IDs and larger requests return `413` before any
mailbox mutation occurs.

### Individual email

| Method and path | Purpose / response type |
|---|---|
| `GET /api/v1/emails/:id` | full email JSON |
| `DELETE /api/v1/emails/:id` | delete one email |
| `PATCH /api/v1/emails/:id/read` | mark one email as read |
| `GET /api/v1/emails/:id/html` | sanitized HTML, `text/html; charset=utf-8` |
| `GET /api/v1/emails/:id/source` | raw RFC 822 source, `text/plain; charset=utf-8` |
| `GET /api/v1/emails/:id/raw` | downloadable EML, `message/rfc822` |
| `GET /api/v1/emails/:id/attachments/:filename` | decoded bytes using the attachment metadata Content-Type |
| `GET /api/v1/emails/:id/actions/relay/preflight` | preview the rule-filtered SMTP envelope recipients before manual relay |
| `POST /api/v1/emails/:id/actions/relay` | relay using the message recipients |
| `POST /api/v1/emails/:id/actions/relay/:relayTo` | relay to one explicit address |
| `GET /api/v1/relay-jobs/:jobID` | inspect an asynchronous relay job |

Native v1 relay routes require outgoing SMTP configuration and return `202`
with an opaque job ID, a base-path-aware `statusUrl`, and the current state.
Poll that URL until the state is `succeeded` or `failed`. Failed jobs expose a
bounded `errorCategory`, never the raw downstream error. When a persistent
mail directory is configured, job records are atomically stored under
`.owlmail-meta/relay-jobs` before enqueueing; queued jobs are resubmitted after
restart. Connection, timeout, queue, and temporary SMTP (4xx) failures retry up to three total attempts with
exponential backoff and bounded jitter; authentication and other classified
permanent failures become terminal immediately. SMTP responses expose `temporary_smtp` for 4xx and `permanent_smtp` for 5xx; 5xx responses become terminal immediately. The response exposes the
attempt count and next scheduled attempt without raw downstream errors.
Completed records expire after 24 hours. The status store keeps at most
1000 jobs; completed records have a one-minute post-completion protection
window and may be evicted under capacity pressure after that window. Active
jobs are never evicted. If all slots are active or protected, a new request
returns `503` with `Retry-After: 1`. Explicit `relayTo` values are limited to
1024 UTF-8 bytes before a status record is created. Persistence failures make
new relay requests return `503` rather than silently accepting volatile jobs.
Recovery is at least once: a crash after downstream acceptance but before the
terminal status commit can cause one duplicate attempt.
Historical `/email` aliases keep their immediate response after durable task
acceptance; the opt-in MailDev facade waits up to 30 seconds for completion. Both use the same
durable task service and retain their response formats.
Automatic forwarding also uses this owner, including SMTP-only recovery.
Successful jobs mean downstream SMTP DATA acceptance, not inbox delivery.
Per-email `relayedAt` and `relayedTo` preserve the last success after history
expires. Optional job `origin`, `key`, `handoffPending`, and `receiptPending`
identify entry-point and repair state. See [Relay delivery and recovery](./Relay-Recovery.md)
for automatic handoff, persistence requirements, and metadata repair semantics.

### Settings and system

| Method and path | Purpose |
|---|---|
| `GET /api/v1/settings` | runtime SMTP, web, outgoing, SMTP-auth, and TLS settings; secrets are omitted |
| `GET /api/v1/settings/outgoing` | current outgoing SMTP settings; password is omitted |
| `PUT /api/v1/settings/outgoing` | replace outgoing SMTP settings |
| `PATCH /api/v1/settings/outgoing` | update selected outgoing SMTP fields |
| `GET /api/v1/health` | unauthenticated liveness check |
| `GET /api/v1/ready` | unauthenticated cached dependency readiness check |
| `GET /api/v1/version` | build/version information |
| `GET /api/v1/ws` | native WebSocket endpoint |
| `GET /api/v1/openapi.json` | base-path-aware OpenAPI 3.1 JSON contract |
| `GET /api/v1/openapi.yaml` | base-path-aware OpenAPI 3.1 YAML contract |

### Optional service endpoints

These endpoints are registered only when their corresponding feature is
enabled. They follow the configured base pathname. Metrics use Web Basic Auth
when configured. MCP uses Web authentication by default. With
[`-mcp-clients-file`](MCP-Reference.md#per-client-http-authorization), each
MCP request needs a client Bearer token and the server enforces that client's
tool list. Web and REST authentication remain separate.

| Method and path | Purpose |
|---|---|
| `GET /metrics` | Prometheus metrics when `-metrics-enabled` is set |
| `GET /mcp` | Open the optional standalone SSE stream for a legacy MCP session |
| `POST /mcp` | Send modern stateless or legacy stateful MCP JSON-RPC messages |
| `DELETE /mcp` | Terminate a legacy MCP session |

Malformed WebSocket upgrade headers or handshake keys return a plain-text
`400` response before a WebSocket connection is established.

The liveness response is independent of remote storage. Readiness returns
HTTP `200` only when every enabled dependency is ready and HTTP `503` while the
cached S3 probe is checking or failing:

```json
{
  "status": "unready",
  "checks": {
    "smtp": { "status": "ready" },
    "mail_storage": { "status": "ready" },
    "attachment_store": {
      "status": "unready",
      "error_category": "permission",
      "checked_at": "2026-09-02T05:45:00Z"
    }
  }
}
```

The response never includes raw SDK errors, endpoints, access keys, secret
keys, or session tokens. A readiness request reads a background-refreshed cache
and does not synchronously contact S3 or downstream SMTP. HTTP and SMTP-only
readiness require the same cached listener, mail-storage, attachment and relay
state. The `relay` check describes worker/queue availability; `outgoing_transport`
describes the configured downstream SMTP/TLS/authentication handshake. They are
`disabled` when no corresponding dependency is configured. Outgoing probes run
every 30 seconds with a five-second deadline, without sending a message. Local
mail-storage and outgoing transport results expire after 45 seconds. Updating
the live outgoing configuration immediately invalidates its previous result.

The following example shows the expected version fields for a tagged release build.

```json
{
  "version": "0.17.1",
  "commit": "<full Git commit SHA>",
  "build_date": "<UTC RFC 3339 timestamp>",
  "branch": "v0.17.1",
  "go_version": "go1.27.5",
  "platform": "linux/amd64",
  "compiler": "gc"
}
```

Release binaries and container images inject the first four values during the
build and smoke-test the version and commit. An ordinary local `go build` uses
development defaults for values that were not injected.

The outgoing settings body supports `host`, `port`, `user`, `password`,
`tlsMode` (`plain`, mandatory `starttls`, or implicit `smtps`),
`insecureSkipVerify`, the six phase timeout fields, `autoRelay`,
`autoRelayAddr`, `allowRules`, and `denyRules`. The legacy `secure=true` field
selects `smtps` for MailDev compatibility. Certificates and hostnames are
verified by default; `insecureSkipVerify` is an explicit unsafe opt-out.
Credentials are rejected in `plain` mode, and `starttls` never falls back when
the extension or handshake is unavailable. `host` is required and `port` must
be between 1 and 65535. Changes are in memory; they do not rewrite process flags
or environment. In PATCH requests, rule lists must be arrays when present; use
an empty array to clear a list because `null` is not an update.

The `smtpAuth` object returned by the settings endpoint is `null` in NO AUTH
mode and reflects the configured username (never the password) when required
authentication is enabled. With both `OWLMAIL_SMTP_USER` and
`OWLMAIL_SMTP_PASSWORD` set, PLAIN/LOGIN authentication is enforced. Supplying
only one credential fails startup. `OWLMAIL_SMTP_AUTH_REQUIRE_TLS=true` makes
AUTH available only after STARTTLS or over SMTPS and requires SMTP TLS to be
enabled; it does not change anonymous delivery in NO AUTH mode. This startup
policy is not writable through the settings API. See
[Operations](./Operations.md#smtp-ingress-limits-and-authentication-modes).

Inbound DATA processing is limited to eight concurrent transactions per process
by default across SMTP, STARTTLS, and SMTPS. Set `OWLMAIL_SMTP_MAX_CONCURRENCY`
or `-smtp-max-concurrency`; `0` means unlimited. At capacity the SMTP client
receives retryable `451 4.3.2`, not an HTTP API error. This process-level startup
setting is not exposed or modified by the settings API.

```bash
curl -u admin:secret \
  -H 'Content-Type: application/json' \
  -X PUT http://localhost:1080/api/v1/settings/outgoing \
  -d '{
    "host": "smtp.example.com",
    "port": 587,
    "user": "relay-user",
    "password": "relay-password",
    "tlsMode": "starttls",
    "connectTimeout": "10s",
    "tlsHandshakeTimeout": "10s",
    "authTimeout": "10s",
    "envelopeTimeout": "10s",
    "dataTimeout": "30s",
    "quitTimeout": "5s"
  }'
```

## Optional MailDev REST facade

Enable the 16 MailDev 3.0.1 compatibility routes explicitly.

```bash
owlmail -maildev-rest-compat
# equivalent environment setting:
OWLMAIL_MAILDEV_REST_COMPAT=true owlmail
```

The default is `false`; with the option off, the routes below return `404`.
`-base-pathname /owlmail` moves them below `/owlmail/api`. They share OwlMail's
listener, HTTPS, CORS/origin protection, and Basic Auth. As in MailDev,
`/api/healthz` remains unauthenticated. The facade delegates to the existing
mailbox, durable read metadata, protected deletion, attachment store, and
outgoing relay worker; it does not create a second index or storage format.

| Method and path | MailDev-compatible result |
|---|---|
| `GET /api/email` | Full email JSON array; supports `skip`, optional `limit`, optional `sort=asc\|desc`, and field/dot-path filters |
| `GET /api/email/summary` | `{items,total,storeTotal,unread,skip,limit}`; defaults to 50, clamps to 200, and supports `search`, `sort`, and `unread=true` |
| `GET /api/email/:id` | MailDev-style detail. This route alone persists the read-on-fetch change |
| `DELETE /api/email/:id` | JSON boolean `true`; missing ID is `404 {"error":"Email was not found"}` |
| `POST /api/email/delete` | Accepts `{"ids":[...]}` and returns `{"deleted":[...],"notFound":[...]}` |
| `DELETE /api/email/all` | JSON boolean `true` |
| `PATCH /api/email/read-all` | Number of messages changed |
| `GET /api/email/:id/html` | HTML with CID sources rewritten to compatibility attachment URLs |
| `GET /api/email/:id/source` | Raw RFC 822 bytes |
| `GET /api/email/:id/download` | `message/rfc822` download named `<id>.eml` |
| `GET /api/email/:id/attachment/:filename` | Streamed attachment with its stored media type |
| `POST /api/email/:id/relay` | Relays to original recipients; JSON boolean `true` after the attempt succeeds |
| `POST /api/email/:id/relay/:relayTo` | Relays to an explicit validated recipient |
| `GET /api/config` | MailDev-shaped `version`, `smtpPort`, `isOutgoingEnabled`, and `outgoingHost` |
| `GET /api/healthz` | Public JSON boolean `true` |
| `GET /api/reloadMailsFromDirectory` | Reloads the configured directory and returns JSON boolean `true` |

### Relay, retry and deletion

The two relay POSTs wait **up to 30 seconds** for a job. This HTTP deadline
is independent of the outgoing SMTP timeout. Ending the wait leaves an accepted
job active. Record `Location` (including any base pathname) and
`X-OwlMail-Relay-Job-ID` even on HTTP 500. Use GET on that URL to check the job.

| HTTP | `X-OwlMail-Relay-Result` | Next step |
|---|---|---|
| 200, JSON `true` | `succeeded` | Downstream SMTP accepted DATA. Final inbox placement remains unknown. |
| 500 | `unconfirmed` | The wait expired or the status was unavailable. Poll the existing job. |
| 500 | `failed` | The worker recorded a terminal failure. Review attempts and receiver logs before considering a retry. |
| 500 | `already_pending` | Another job is active for this message. This request created no job and has no `Location`. |

Same-origin browser and non-browser clients can read these headers directly.
OwlMail's CORS policy does not expose `Location` or the custom headers to
cross-origin JavaScript. If a client cannot read the headers or the connection
drops, inspect `GET /api/v1/relay-jobs?email_id=<id>` and downstream evidence.
Other errors
can occur before submission. An empty or expired history cannot establish
non-delivery. **Do not automatically replay the POST.** A fresh POST after a
terminal result can submit the same message again.

The worker handles transient failures with up to three attempts in total.
A permanent SMTP 5xx ends that job immediately. Even a failed job can have
an uncertain SMTP outcome if an acknowledgment was lost. After ruling out
duplicate delivery, use `POST /api/v1/relay-jobs/:jobID/retry` only for a
retained failed job. It needs the source message and a valid configuration,
keeps the recorded recipients and returns a **new** job (202). Retrying a
pending or successful job returns 409. See [relay recovery](Relay-Recovery.md).

Single, batch and all-mail deletes can return **409** with
`X-OwlMail-Delete-Conflict: source_protected`. The legacy error text mentions a
pending relay. Active readers or unavailable source protection can also block
deletion. Wait for the source to be released and re-list the mailbox before
retrying. A batch can be partially applied if a later item fails. A second
single delete of an absent ID returns 404. Deletion does not cancel a relay.

Compatibility errors have the single-field shape `{"error":"..."}`. JSON,
HTML, source, EML, and attachment responses preserve their corresponding
Content-Type. The facade changes neither routes nor DTOs under `/api/v1`.

This option provides **REST compatibility only**. OwlMail does not expose a
Socket.IO server, namespace handshake, polling transport, or MailDev events such
as `newMail` and `deleteMail`. `/socket.io` remains OwlMail's historical native
RFC 6455 alias and is not part of this facade.

## Unversioned compatibility routes

These routes use names historically associated with MailDev and are retained
for existing OwlMail integrations. Prefer `/api/v1` for new code.

| Method and path | Versioned equivalent or purpose |
|---|---|
| `GET /email` | `GET /api/v1/emails` |
| `GET /email/:id` | `GET /api/v1/emails/:id` |
| `GET /email/:id/html` | `GET /api/v1/emails/:id/html` |
| `GET /email/:id/attachment/:filename` | `GET /api/v1/emails/:id/attachments/:filename` |
| `GET /email/:id/download` | `GET /api/v1/emails/:id/raw` |
| `GET /email/:id/source` | `GET /api/v1/emails/:id/source` |
| `DELETE /email/:id` | `DELETE /api/v1/emails/:id` |
| `DELETE /email/all` | `DELETE /api/v1/emails` |
| `PATCH /email/read-all` | `PATCH /api/v1/emails/read` |
| `PATCH /email/:id/read` | `PATCH /api/v1/emails/:id/read` |
| `POST /email/:id/relay` | `POST /api/v1/emails/:id/actions/relay` |
| `POST /email/:id/relay/:relayTo` | `POST /api/v1/emails/:id/actions/relay/:relayTo` |
| `GET /email/stats` | `GET /api/v1/emails/stats` |
| `GET /email/preview` | `GET /api/v1/emails/preview` |
| `POST /email/batch/delete` | batch delete using `{ "ids": [...] }` |
| `POST /email/batch/read` | batch mark-read using `{ "ids": [...] }` |
| `GET /email/export` | `GET /api/v1/emails/export` |
| `GET /socket.io` | native WebSocket, **not** the Socket.IO protocol |
| `GET /config` | `GET /api/v1/settings` |
| `GET /config/outgoing` | `GET /api/v1/settings/outgoing` |
| `PUT /config/outgoing` | `PUT /api/v1/settings/outgoing` |
| `PATCH /config/outgoing` | `PATCH /api/v1/settings/outgoing` |
| `GET /healthz` | `GET /api/v1/health` |
| `GET /readyz` | `GET /api/v1/ready` |
| `GET /reloadMailsFromDirectory` | reload the configured mail directory |

## WebSocket protocol

Both WebSocket paths implement standard RFC 6455 WebSockets. Browsers do not
apply CORS to a WebSocket, so the upgrade handshake enforces the same browser
origin policy described above: an upgrade carrying a disallowed `Origin` is
refused, and one carrying no `Origin` is accepted. A successful connection first
receives:

```json
{ "type": "connected", "message": "WebSocket connection established" }
```

Server events are:

```json
{ "type": "new", "email": { "id": "aB3dEfGh", "subject": "Welcome" } }
```

```json
{ "type": "delete", "id": "aB3dEfGh" }
```

Clients may send `{ "type": "ping" }` and receive `{ "type": "pong" }`.
There is no Socket.IO framing, event negotiation, or fallback transport.

## Optional MailCatcher REST facade

Set `-mailcatcher-rest-compat` or `OWLMAIL_MAILCATCHER_REST_COMPAT=true` to
expose MailCatcher-style message routes. The facade is disabled by default and
follows OwlMail's base path and Web Basic Auth policy.

| Method and path | Purpose |
|---|---|
| `GET /messages` | list message metadata |
| `DELETE /messages` | delete all messages |
| `GET /messages/:id.json` | message metadata, formats, and attachments |
| `GET /messages/:id.html` | HTML body with CID URLs rewritten |
| `GET /messages/:id.plain` | plain-text body |
| `GET /messages/:id.source` | RFC 822 source |
| `GET /messages/:id.eml` | downloadable RFC 822 message |
| `GET /messages/:id/parts/*` | attachment or inline MIME part selected by the wildcard content ID path |
| `DELETE /messages/:id` | delete one message |

This is a REST migration aid. It does not emulate MailCatcher's WebSocket bus
or integer identifier allocation; clients must treat IDs as opaque strings.

## MailDev migration boundary

MailDev 3.0.1 documents its REST API under `/api`, provides
`/api/email/summary` and `/api/email/delete`, marks a message read when its detail
is fetched, and uses Socket.IO events. OwlMail's opt-in REST facade supports the same 16 method/path pairs. [Paired tests](Comparison-and-Migration.md#maildev-migration) found differences in 10 samples. See the [upstream MailDev REST reference](https://github.com/maildev/maildev/blob/96db5ad2c3680c682d8e57c7c8834c83f8c0ee7a/docs/rest.md)
and validate non-REST clients rather than assuming a complete drop-in replacement.

| Area | MailDev 3.0.1 | OwlMail |
|---|---|---|
| API prefix | `/api` (plus optional base pathname) | same when the facade is enabled; native routes remain available |
| list shape | MailDev-defined email list/summary shapes | similar structure with field and timestamp differences. Native `/api/v1` uses OwlMail envelopes |
| detail read state | detail fetch marks read | same only at `/api/email/:id`; native detail remains side-effect free |
| batch delete | `POST /api/email/delete` | facade uses the same method and path. Protected sources can return 409 |
| live protocol | Socket.IO, `newMail` / `deleteMail` | native WebSocket, `new` / `delete` |
| configuration | MailDev 3.0.1 CLI and config | documented OwlMail flags and supported MailDev environment aliases |

Before migrating an automated client:

1. Test existing clients against the facade, or migrate new code to `/api/v1`.
2. Reuse `MAILDEV_BASE_PATHNAME` as an OwlMail base-path alias if needed.
3. Replace Socket.IO code with a native WebSocket client; the REST switch does not cover it.
4. When using native detail routes, continue to mark messages read explicitly.
5. Exercise delete, relay, attachment, authentication, and error paths in a
   staging environment.

For the broader comparison, see the
[feature, API, and migration guide](./Comparison-and-Migration.md).

## Cursor waits and test-run selectors

- `GET /api/v1/emails/cursor` returns a process-scoped committed delivery cursor.
- `POST /api/v1/emails/wait` replays retained mail after that cursor and waits
  for a bounded number of matching deliveries.
- `DELETE /api/v1/test-runs/:runID/emails` deletes a bounded snapshot belonging
  to one test run, preserving pending relay sources.

Native lists, previews, and exports accept exact `run_id` and `recipient` query
selectors. Send `X-OwlMail-Run-ID` to group captured messages. These selectors
are test organization, not authentication or tenant isolation. See the
[delivery wait contract](../en/Delivery-Waits-and-Test-Runs.md) for cursor
expiry, timeout results, quotas, and cleanup semantics.

## Deterministic email checks

`POST /api/v1/emails/:id/check` inspects a detached email snapshot without marking it read or fetching URLs. The request accepts case-sensitive `subject_contains` and `text_contains` arrays, an exact `attachment_count`, and attachment expectations by original `filename` with optional `content_type`, `sha256`, and `max_bytes`. Duplicate filenames fail the expectation rather than selecting an arbitrary attachment.

`allowed_link_hosts` checks exact, case-insensitive HTTP(S) hostnames from plain text URLs, HTML anchors, and images. CID and relative references are reported but are not HTTP(S) host checks. This is a content assertion, not a security scanner. Inspection uses the stored, sanitized HTML.

`extract` accepts unique names, RE2 patterns, and a `source` of `text` (default), `subject`, or `html`. The first capture group is returned when present; otherwise the entire match is returned. No match produces an empty array.

```json
{
  "subject_contains": ["Verify"],
  "text_contains": ["Your code"],
  "allowed_link_hosts": ["app.example.test"],
  "extract": [{"name": "code", "pattern": "code ([0-9]{6})"}]
}
```

HTTP 200 contains `passed`, individual `checks`, `links`, and `extractions`. Assertion failures set `passed: false`; invalid requests return 400, oversized requests return 413, and missing mail returns 404. Requests are limited to 64 KiB, 100 combined selectors, and 2 MiB per inspected body. Links and matches per extraction are capped at 200 with explicit truncation flags. Extracted values also share a 2 MiB aggregate UTF-8 byte budget; exhausting it sets `extractions_truncated`. A truncated link list fails the allowed-host assertion. CI should also reject truncation when complete extraction is required.

## Delivery workflows

`GET /api/v1/relay-jobs` and `GET /api/v1/webhook-deliveries` accept `status`, exact `email_id`, and `limit` (1..1000, default 100). Responses report `more_possible` and `persistence_healthy`; webhook responses also report `enabled`. Relay jobs include queued, succeeded, and failed states. Webhook history contains terminal outcomes, target names, HTTP status, attempts, and sanitized error categories; URLs, credentials, payloads, and raw errors are excluded. Webhook history is bounded to at most 1000 records, 24 hours, and 2 MiB of encoded history (oldest records are pruned to fit) and persists under `.owlmail-meta/webhook-history` when a spool is configured. Mailbox cleanup preserves workflow metadata.

`POST /api/v1/relay-jobs/:jobID/retry` starts a new durable job only from a failed record and retains the original confirmed recipients. The source email must still exist. Concurrent pending relays for that email are rejected.

`POST /api/v1/webhook-deliveries/:jobID/retry` replays only failed named targets that are still configured, using the original delivery ID for receiver deduplication. Successful targets are excluded. A replay replaces that delivery's terminal summary with its latest outcomes. Current target credentials/templates apply. The source email must still exist. Replays are serialized per delivery within the process; queue-only errors recover through the existing queue. A failed enqueue can leave recoverable outbox work, so delivery remains at least once. Receivers must deduplicate delivery IDs.

An accepted replay returns 202, a missing record/source returns 404, an ineligible or pending replay returns 409, and a disabled or unavailable webhook queue/persistence service returns 503. History persistence failure is visible through `persistence_healthy: false`; it does not change SMTP acceptance. History is diagnostic metadata, not an audit log or an exactly-once guarantee. Malformed history is quarantined and delivery startup continues; recovery health remains false until a clean restart. Deletion-side relay storage failures also report unhealthy persistence.

## Structured reply destinations

OwlMail 0.12.0 added optional `replyTo` to full native email responses and
MailDev compatibility email responses. It is an ordered array using each API's
existing address shape, parsed from one valid `Reply-To` header. It is omitted
when the header is absent, malformed, or repeated. Original header values remain
available in `headers`, and restoring EML files reconstructs the same field.
`replyTo` identifies reply destinations; MailDev's `inReplyTo` is the separate
`In-Reply-To` message identifier. Summary responses and search behavior are
unchanged. The inbox detail view displays reply destinations as escaped text.

## Gated multiuser mailbox status

Normal release binaries still reject multiuser serving. For isolated integration
acceptance, `GET /api/v1/me/mailbox` reports only the authenticated identity's
current delivery state. It contains no address, owner ID, mail count, or global
recovery information; an unverified address never reveals pending-history
existence. The served multiuser OpenAPI documents the exact response combinations.

- No asserted address: `ready / unbound / none / none`.
- Unverified address: `ready / verification_required / none / verify_email`.
- Blocked or conflicting binding: `ready / conflict / none / contact_operator`.
- Owned route: `ready / bound / none|retained|complete / none`.
- This identity's pending history merge: `recovering / bound / merging / retry`.

The values above are `mailbox_state / delivery_state / history_state / action`.
`retained` means an authorized prior binding left historical pending mail isolated;
it does not grant access to that history. Authority failures return HTTP 503, not
an apparently empty inbox. This status query does not create bindings, although
the shared trusted-login middleware may initialize the caller's personal mailbox.
Standalone routes and authentication are unchanged.
