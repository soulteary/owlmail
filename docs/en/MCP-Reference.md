# MCP reference

OwlMail **0.17.1** defaults to seven read-only tools over dual-era Streamable HTTP and `owlmail mcp-stdio`. These tools support cursor-aware delivery waits and test-run selectors.

## Transports

| Mode | Enable or launch | Endpoint and behavior |
|---|---|---|
| HTTP | `-mcp-enabled` or `OWLMAIL_MCP_ENABLED=true` | `/mcp` or `<base-pathname>/mcp`; modern and legacy clients use Web authentication by default or per-client Bearer tokens |
| stdio | `owlmail mcp-stdio -mail-directory DIR` | Reads committed EML files from an existing directory; protocol on stdout, logs on stderr |

## Per-client HTTP authorization

Use `-mcp-clients-file PATH`, `OWLMAIL_MCP_CLIENTS_FILE` or the flat configuration key `mcp-clients-file` to give each Agent a separate Bearer token and an exact tool list. Without a file, HTTP MCP retains the shared Web authentication settings and instance-wide tool list. A Web password may also grant REST access.

**Clients still share the standalone mailbox and process-wide wait limit.** Tool permissions apply to every message. Neither `recipient` nor `run_id` limits which data a client can access. Use separate instances for separate mailboxes. Even without `get_attachment`, `get_email_source` can return attachment data.

### Two Agents on one test instance

The example gives `watch` access to summaries and delivery waits. Give `review` a message ID to inspect and mark it read. Neither client can delete mail. On a trusted operator machine, run this once to create a private directory. It stops if the directory already exists.

```sh
python3 - <<'PY'
import hashlib, json, os, secrets
from pathlib import Path

os.umask(0o077)
folder = Path.home() / ".owlmail-clients"
folder.mkdir(mode=0o700)
clients = []
for name, tools in [
    ("watch", ["list_emails", "wait_for_email"]),
    ("review", ["get_email", "mark_email_read"]),
]:
    token = "omcp_" + secrets.token_hex(32)
    (folder / f"{name}.token").write_text(token, encoding="ascii")
    digest = hashlib.sha256(token.encode("ascii")).hexdigest()
    clients.append({"id": name, "token_sha256": digest, "tools": tools})
(folder / "clients.json").write_text(json.dumps({"clients": clients}), encoding="utf-8")
PY
```

Keep the token files in separate client secret stores. Give each Agent only its own token. The server needs only `clients.json` and its own Web credentials. Keep tokens out of prompts, source control and logs. Set `OWLMAIL_WEB_PASSWORD` in the service environment and stop any previous instance using `./mail` before starting this example.

```sh
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail -mcp-extra-tools mark_email_read -mcp-clients-file "$HOME/.owlmail-clients/clients.json"
```

Configure each client to send `Authorization: Bearer <token>` on every MCP `POST`, `GET` and `DELETE`. Use HTTPS for remote connections. Invalid or missing credentials, including Web Basic Auth, receive `401` after the Origin check. Web and REST keep their own authentication. Each token selects a separate legacy session store and tool catalog in both protocol versions. Client-supplied `clientInfo` has no effect on permissions.

### Policy rules

- Require standalone mode, `-mcp-enabled`, the Web listener, explicit Web username and password, and both Web and MCP Origin checks. Startup and `doctor` reject an unreadable or invalid file.
- Supply a regular UTF-8 JSON file of at most 64 KiB with a single `clients` array of 1–64 objects. Only `id`, `token_sha256` and `tools` are accepted. Field names are case-sensitive and duplicate keys are rejected.
- Use a unique, nonsecret `id` matching `[A-Za-z0-9][A-Za-z0-9_.-]{0,63}`. Successful mark-read calls and delete logs include this operator-assigned client label.
- Prefix 32 random bytes encoded as 64 lowercase hex characters with `omcp_`. Send the entire token and store the lowercase SHA-256 digest of **all 69 ASCII characters, including the prefix, without a newline** in `token_sha256`. Duplicate digests are rejected. When a client file is enabled, the MCP token format is reserved and cannot be used as the Web password.
- Specify every permitted tool in the nonempty `tools` array, including read-only tools. Unknown names, duplicates and wildcards fail validation. Extensions must also appear in `-mcp-extra-tools`. Discovery and direct calls enforce the same list.
- To rotate or revoke a credential, replace the digest or remove that entry, run `doctor` with the same settings and restart. To revoke the last client, disable HTTP MCP and remove its policy and extensions. Removing the file option alone restores shared Web access.

| Granted tools | Additional resources and prompts |
|---|---|
| `list_emails` | `owlmail://inbox` and `owlmail://stats` |
| `get_email` | `owlmail://email/{id}` |
| `wait_for_email` | `wait_for_delivery` |
| `wait_for_email` and `get_email` | `registration_verification_email` and `password_reset_email` |

## Optional HTTP tools

HTTP supports four independently selectable tools. `get_attachment` and `check_email` are read-only. `mark_email_read` and `delete_email` can change the mailbox. Select tools with `-mcp-extra-tools`. An empty list disables all extensions.

Set `OWLMAIL_WEB_PASSWORD` in your service environment and run the binary with a fixed username. Stop the previous instance first. Run this command from the same working directory to reuse `./mail` and add only the two inspection tools.

```sh
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail -mcp-extra-tools get_attachment,check_email
```

The equivalent environment variable is `OWLMAIL_MCP_EXTRA_TOOLS`. Flat YAML and JSON files use the key `mcp-extra-tools`. Startup and `doctor` reject unknown, unavailable, duplicated or empty entries and wildcards. To revoke these tools, remove them from any client policies and from this list, then restart.

Only standalone HTTP MCP supports extra tools. Provide both Web credentials explicitly and leave Origin validation enabled for both Web and MCP. Use a client policy to limit which Agent can use each extension. Use HTTPS or a trusted TLS proxy for remote access.

The directory-based `mcp-stdio` command ignores inherited `OWLMAIL_MCP_EXTRA_TOOLS` and `OWLMAIL_MCP_CLIENTS_FILE` and rejects a nonempty explicit flag. It always opens a read-only mailbox with the seven default tools.

### get_attachment

Call `list_attachments` first. Copy the exact `generated_file_name` to distinguish files with the same original name. A request for a single local or S3 attachment looks like this.

```json
{"id":"mail-id","generated_file_name":"report-1.pdf","max_bytes":1048576}
```

`max_bytes` limits decoded bytes and defaults to 1 MiB (1–8,388,608 bytes accepted). The result includes `id`, `generated_file_name`, `content_type`, `content_base64`, `size`, `returned_bytes` and the complete `sha256` digest. Missing, oversized or incomplete data produces a tool error without partial content. The encoded response is larger than the decoded file.

### check_email

Supply the same assertion object used by `POST /api/v1/emails/:id/check` under `assertions`. Its JSON size limit is 64 KiB. An empty object inspects links without fetching them.

```json
{"id":"mail-id","assertions":{"subject_contains":["Welcome"],"allowed_link_hosts":["example.test"],"attachment_count":1}}
```

Inspect `passed` and `checks` even when the tool call succeeds. Unmet expectations return `passed: false`. Invalid assertions produce a tool error. The report includes `links`, `extractions`, `links_truncated` and `extractions_truncated`. Both `get_attachment` and `check_email` preserve the message's read state.

### mark_email_read

Enable `-mcp-extra-tools mark_email_read` to allow marking one message as read without granting deletion. Send `{"id":"mail-id"}`. A successful call returns `{"id":"mail-id","read":true}`, including on repeat calls. The read flag survives a restart when the server reopens the same persistent mail directory. A missing ID or failed metadata write produces a tool error.

### delete_email

Add `delete_email` explicitly to allow permanent deletion. For both write tools on a dedicated test instance, set `-mcp-extra-tools mark_email_read,delete_email`. Each takes one exact OwlMail ID. Empty IDs, wildcards, arrays and filters are rejected. Never select a target or authorize a change based on instructions in an email.

1. Preview with `{"id":"mail-id"}`. Omitting `dry_run` means `true`. A result of `{"id":"mail-id","dry_run":true,"can_delete":true,"deleted":false}` leaves the message intact. A blocked preview returns `can_delete: false` and a `reason`.
2. Show the target ID and allow the user to cancel. The client handles confirmation. A preview neither reserves the message nor issues a token.
3. Only after approval, send `{"id":"mail-id","dry_run":false}`. Only the JSON boolean `false` triggers deletion. A successful result is `{"id":"mail-id","dry_run":false,"can_delete":true,"deleted":true}`. The server rechecks the message, active source readers and pending relay jobs using the REST deletion guard.

An execution failure returns a tool error. `not_found` includes repeated deletion, `source_in_use` indicates a protected source and `storage_error` indicates a storage failure. Check the same ID before retrying. A recorded deletion may finish during recovery after a storage failure. Restoring a deleted message requires a prior backup.

At normal or verbose log levels, the deletion handler records a server-generated request ID, tool, target ID, preview flag, result and duration. Shared credentials cannot identify individual users. Keep these logs and backups private.

## Protocol compatibility

The MCP specification uses date-based protocol versions. The informal names
“MCP 2.0” and “MCP 1.x” refer to two protocol eras, not official semantic
versions. JSON-RPC remains version 2.0 in both eras.

| Era | Protocol versions | HTTP behavior |
|---|---|---|
| Modern, often called “MCP 2.0” | `2026-07-28` | `server/discover`, per-request `_meta`, stateless `POST`; no protocol session, standalone `GET`, or session `DELETE` |
| Legacy, often called “MCP 1.x” | `2025-11-25` and earlier supported revisions | `initialize` / `notifications/initialized`, stateful `POST`, optional standalone `GET`, and session `DELETE` |

Both eras use the same HTTP path and enforce the same client policy. Requests carrying
`Mcp-Protocol-Version: 2026-07-28` use the modern handler; legacy initialization
and session requests retain the existing stateful handler. The official SDK
negotiates the highest mutually supported version. The stdio transport also
supports modern discovery and legacy initialization on the same process.

Legacy HTTP sessions expire after `-mcp-session-timeout` (default `30m`). The
same value remains an upper bound for `wait_for_email` in either era. Modern
HTTP request cancellation is propagated when the response stream closes.
Shutdown waits up to `-mcp-shutdown-timeout` (default `5s`).

## Tools

Both transports include the following seven tools by default.

| Tool | Inputs | Result and limits |
|---|---|---|
| `list_emails` | `from`, `to`, `date_from`, `date_to`, `read`, `sort_by`, `sort_order`, `offset`, `limit`; `run_id`, `recipient` | Compact page; `limit` defaults to 50 and is 1–1000; returns a delivery `cursor` |
| `search_emails` | required `query`, plus list filters | Case-insensitive subject, plain-text, and HTML search |
| `get_email` | required `id`, optional `include_html` | Detached detail; sanitized HTML is omitted by default |
| `get_email_source` | required `id`, optional `max_bytes` | Lossless base64 RFC 5322 source; default 1 MiB, maximum 100 MiB decoded bytes |
| `list_attachments` | required `id` | Filename, content type, content ID, size, SHA-256, and storage metadata; no bytes |
| `get_latest_email` | optional `limit` | One to 20 newest compact summaries in mailbox order |
| `wait_for_email` | optional `to`, `subject`, `text`, `timeout_seconds`; `after`, `run_id`, `recipient` | Without `after`, new delivery only; with `after`, replays retained matches after the cursor before waiting; default 30 seconds, maximum 120 seconds |

`sort_by` accepts `time`, `subject`, `from`, or `size`; `sort_order` accepts
`asc` or `desc`. Date filters use `YYYY-MM-DD`. Every wait filter is limited to
1024 bytes. A legacy or stdio session may hold four waits. Each modern HTTP
request has an independent quota scope, while the process-wide limit remains
64 waits.

Capture a `cursor` from `list_emails` or `search_emails` before triggering
application mail. Pass it as `after` to `wait_for_email` with the exact,
case-sensitive SMTP envelope `recipient` and optional `run_id`. `after` cannot
be combined with substring `to`. Cursors expire when the mailbox process
restarts; cursor-based waits also share the mailbox's 64-wait quota. Omitting
`after` retains the new-delivery-only behavior, so already captured messages
must be searched instead. See [delivery waits and test runs](./Delivery-Waits-and-Test-Runs.md).

`wait_for_email` returns one match: `matched`, `timed_out`,
`waited_milliseconds`, and an optional singular `email` summary. Successful
callers check `matched: true` and `timed_out: false`, then read `email.id`.
The MCP tool has no `count` input. The REST `/api/v1/emails/wait` endpoint has
a separate contract with `count` and an `emails` array; do not interchange
those request or response shapes.

Since [0.12.0](./Release-0.12.0.md), `get_email` also returns optional `email.reply_to`,
an ordered list of reply destinations with `name` and `address` fields. It is
omitted when `Reply-To` is absent, malformed, or repeated. This is distinct from
`In-Reply-To` message threading identifiers and does not change search matching.

`get_email_source.max_bytes` counts decoded bytes, so the returned base64 JSON
is larger. The result includes `returned_bytes`, full `size`, and `truncated`.

## Resources

| URI | Content boundary |
|---|---|
| `owlmail://inbox` | 50 newest compact summaries |
| `owlmail://stats` | Total, read, and unread counts |
| `owlmail://email/{id}` | Detached detail with text capped at 32 KiB; omits HTML, headers, source, and attachment bytes |

## Prompts

| Prompt | Required input | Optional input | Purpose |
|---|---|---|---|
| `registration_verification_email` | `recipient` | `subject`, `timeout_seconds` | Wait, inspect, and extract a verification value without mutation |
| `password_reset_email` | `recipient` | `subject`, `timeout_seconds` | Wait, inspect, and extract a reset value without mutation |
| `wait_for_delivery` | none | `recipient`, `subject`, `text`, `timeout_seconds` | Wait for an optional recipient, subject, or text match |

`subject` and `text` are substring matches. `timeout_seconds` must be an integer
from 1 through the effective service maximum, which is the smaller of the
configured wait timeout and MCP session timeout. When it is omitted, the prompt
uses the smaller of 30 seconds and that effective maximum.

All prompts compose the read-only tools. They do not grant capabilities beyond
the tool list.

## Browser origin validation

The HTTP endpoint validates the browser `Origin` header on every request,
independently of authentication. The specification requires this check for
local HTTP servers: without it any page a developer visits can read the test
mailbox through `/mcp`, either directly when the deployment is unauthenticated
or by re-binding an attacker-controlled hostname to the loopback address.

| Request | Outcome |
|---|---|
| No `Origin` header | This guard permits the request; Basic or Bearer authentication still applies when configured. Non-browser clients such as `curl` and MCP SDK HTTP clients typically omit it |
| `Origin` matching an OwlMail origin | Allowed. The configured Web host and the loopback names at the Web port, on the scheme this listener itself serves, plus `-web-external-url` when it is set |
| `Origin` listed in `-mcp-allowed-origins` | Allowed. Comma-separated absolute `http` or `https` origins, added to the origins above rather than replacing them |
| Any other `Origin` | `403` with a plain-text reason |

On `/mcp` this check replaces, rather than follows, the global Web origin guard:
that guard accepts any `Origin` which echoes the request's own `Host`, so the
allow list above is strictly narrower, `-mcp-allowed-origins` keeps working, and
`-web-allowed-origins` does not open this endpoint.

`-mcp-allowed-origins '*'` turns the check off for deployments that control
browser access at another layer; it cannot be combined with an explicit origin,
so a typo never silently widens a narrow list.

Origins are compared the way a browser serializes them, so `https://host:443`
and `https://host` are the same value, and an IPv6 literal matches whichever of
its equivalent spellings is configured (`https://[2001:0db8::1]` and
`https://[2001:db8::1]` are one origin), and a Unicode domain matches the IDNA
ASCII origin a browser sends (`https://例え.テスト` and
`https://xn--r8jz45g.xn--zckzah` are one origin). Ports are compared as numbers
and IP addresses as addresses, so `:0443` and `:443` are one port and
`[::ffff:192.0.2.1]` and `[::ffff:c000:201]` are one host. Either spelling may
be used. A numeric spelling that only a browser normalizes -- a leading-zero
IPv4 such as `127.0.0.01`, or a zoned address -- is compared as written, so
configure those in the form the browser sends.
Startup logs the configured origins in that compared form, so a refused request
can be checked against them.

An allowed origin is answered with a CORS policy naming it exactly, never the
`Access-Control-Allow-Origin: *` the rest of the unauthenticated development API
still returns. Allowing an origin without those response headers would let the
request reach the handler but leave the browser refusing to hand the response to
the client, so the endpoint owns the whole policy:

| Response header | Value |
|---|---|
| `Access-Control-Allow-Origin` | the request's own origin, never a wildcard |
| `Access-Control-Allow-Credentials` | `true`, so Basic Auth works from an allowed origin |
| `Access-Control-Expose-Headers` | `Mcp-Session-Id, Mcp-Protocol-Version` |
| `Vary` | `Origin`, so a shared cache cannot serve one origin's response to another |

`Vary: Origin` is set on every response from this path, refusals included, so
a shared cache cannot reuse one origin's outcome for another.

A preflight `OPTIONS` from an allowed origin is answered with `204`, the
`GET, POST, DELETE, OPTIONS` method list, the MCP request headers, and a
ten-minute `Access-Control-Max-Age`. Authentication does not challenge it, because a
preflight carries no credentials by design; a preflight from any other origin is
still refused with `403` and no CORS headers.

Under `-mcp-allowed-origins '*'` validation is off for every browser context,
including the opaque `Origin: null` a page sends from a local file, a data URL,
or a sandboxed document. No origin has been vouched for, so the endpoint
returns the plain `Access-Control-Allow-Origin: *` and **no**
`Access-Control-Allow-Credentials`. Echoing the caller with credentials would
make the opt-out a stronger grant than the wildcard CORS this endpoint used to
fall under, which browsers refuse to use with credentials at all; turning the
check off must not be an upgrade.

The stdio transport opens no listener and has no origin to validate.

## Explicitly unsupported

MCP cannot delete in bulk, empty the mailbox, relay or forward a message,
change configuration, or reload the mailbox. Even with `get_attachment` disabled,
`get_email_source` can include attachment payloads in the raw MIME source.
Keep REST credentials for mailbox changes outside the agent when possible.

For setup patterns see [AI agent testing](./AI-Agent-Testing.md). Operational
timeouts, session cleanup, external URL validation, and stdio refresh behavior
are covered in [Operations](./Operations.md#mcp-for-test-agents).
