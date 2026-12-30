# AI agent testing

By default, an agent can wait for delivery, inspect a message and extract
a verification code or link through seven read-only MCP tools. This workflow
works with [OwlMail 0.17.1](./Release-0.17.1.md) and the current checkout.
OwlMail 0.17.1 also offers four optional tools over authenticated HTTP.
The [0.11.1 release notes](./Release-0.11.1.md) document the addition of
delivery cursors and test-run filters to both MCP transports.

Run the [Go SDK example](../../examples/testing/mcp/README.md) to exercise
HTTP and stdio with a compiled OwlMail binary, synthetic SMTP deliveries
and no external model. It checks registration links, reset code format,
invoice metadata, a normal timeout and the final unread state.

## Choose a transport

| Transport | Use when | Security boundary |
|---|---|---|
| Streamable HTTP | OwlMail is already running beside the application or in CI | Shares the Web listener, HTTPS and base path. Use Web authentication or a per-client Bearer token |
| stdio | A local agent can launch the OwlMail binary and read an existing mail directory | Opens no listener; protocol uses stdout and logs use stderr |

### Streamable HTTP

Stop any instance using ports 1025 and 1080. Set a nonempty `OWLMAIL_WEB_PASSWORD` in this shell. The local server uses `./mail`, separate from the Docker quick-start volume. After starting it, repeat step 2 of the [quick start](../../README.md#quick-start-receive-your-first-email) in another terminal and ask the agent to find **Hello OwlMail**.

```bash
OWLMAIL_WEB_PASSWORD="${OWLMAIL_WEB_PASSWORD:?}" ./owlmail -mcp-enabled -web-user agent -web-ip 127.0.0.1 -ip 127.0.0.1 -mail-directory ./mail
```

Connect the MCP client to `http://127.0.0.1:1080/mcp` and supply the Basic Auth
credentials. With `-base-pathname=/owlmail`, the endpoint is
`http://127.0.0.1:1080/owlmail/mcp`; the unprefixed path stays unavailable.
The same endpoint negotiates modern stateless `2026-07-28` clients and legacy
stateful clients automatically. Use HTTPS and network access controls for any
non-local endpoint.

### stdio

```json
{
  "mcpServers": {
    "owlmail": {
      "command": "/absolute/path/to/owlmail",
      "args": ["mcp-stdio", "-mail-directory", "/absolute/path/to/maildir"]
    }
  }
}
```

The directory must already exist. The bridge rescans committed EML files every
500 ms and never performs recovery, migration, quarantine, relay, webhooks, or
retention cleanup.

## Give two agents different permissions

For a shared test mailbox, run the [two-agent example](../../examples/testing/mcp/README.md).
It grants `list_emails` and `check_email` to the checker, and `get_email` and
`mark_email_read` to the triage client. Each sends its own Bearer token.
Configure `-mcp-clients-file` and enable the required extra tools at the
instance level. Check `tools/list` with each client after restarting.
A read flag changed by one client is visible to the other. For private
mailboxes, run separate instances. See the [client policy](MCP-Reference.md).

## Reliable agent workflow

Use a [delivery cursor](./Delivery-Waits-and-Test-Runs.md) to include mail
delivered before the wait starts. Get the cursor and wait in the same OwlMail
process. A separate stdio observer has its own cursors.

1. Create a unique recipient and, optionally, an `X-OwlMail-Run-ID` test group.
2. Call `list_emails` and save its `cursor` before triggering the application.
3. Trigger registration, password reset, notification, or another mail action.
4. Call `wait_for_email` with `after`, the exact envelope `recipient`, and any
   `run_id`, subject, or text filter. Do not combine `after` with substring `to`.
5. Require `matched: true` and `timed_out: false`, then use `email.id` with
   `get_email`; keep `include_html=false` unless plain text lacks the value.
6. In the default workflow, report the assertion and `web_url` only.

Example instruction:

```text
Before the test action, save the cursor returned by list_emails. After the
action, call wait_for_email with that cursor as after, exact recipient
signup+run-42@example.test, subject "Verify", and timeout_seconds 60. Check the
result, extract the verification URL from plain text, and return the Web link.
```

The built-in `registration_verification_email`, `password_reset_email`, and
`wait_for_delivery` prompts start a live wait without a cursor. Trigger the
application concurrently while that wait is active. A serial client should
use the cursor sequence above. If the trigger has already run without a
cursor, use `search_emails` for the unique recipient or verify the recipient
before choosing a message from `get_latest_email`.

MCP `wait_for_email` returns a single `email` summary and accepts no `count`.
REST `/api/v1/emails/wait` is a separate API: it accepts `count` and returns an
`emails` array. Agent tool calls must use the MCP shape above.

## Optional actions over authenticated HTTP

Choose the tools with `-mcp-extra-tools`. Use an isolated,
single-owner HTTP instance with explicit Web credentials and browser origin
checks. Grant only the tools needed for the test. Directory stdio keeps
the seven read-only tools. The [Go SDK example](../../examples/testing/mcp/README.md)
exercises both `2026-07-28` and `2025-11-25` and includes a terminal review.

- For a content assertion, call `check_email` with the selected ID and an
  `assertions` object. Require `passed: true` before proceeding.
- If metadata alone is insufficient, pass the `generated_file_name` from
  `list_attachments` to `get_attachment` with a small `max_bytes`. Check the
  decoded size and SHA-256 in memory. Keep the bytes out of reports.
- Only call `mark_email_read` when the user requests that specific change.
  Require the selected ID and `read: true`.
- To remove one authorized message, first call `delete_email` with just its
  ID. Require `dry_run: true`, `can_delete: true` and `deleted: false`. Show
  that ID to the user. On cancellation stop without sending a second call.
  After explicit confirmation, submit the same ID with `dry_run: false`.
  Check `deleted: true` and verify the result independently. A relay may
  have reserved the source after preview. Stop on error and check its state
  before retrying.

The client collects confirmation. The server can act on any permitted call
with an explicit boolean `false`. A preview grants no reservation. Remove
the grants and the extra tools, then restart to revoke them. This cannot restore deleted
messages. Keep run-wide cleanup in the outer test harness.

## Guardrails

- MCP is disabled by default.
- The seven default tools are closed-world, read-only, idempotent and
  non-destructive. Clients without a policy share the instance's Web authentication settings.
- `wait_for_email` is event-driven, limited to 120 seconds, four concurrent
  calls per legacy or stdio session, and 64 per process. Modern HTTP requests
  have independent quota scopes; cursor waits also use the mailbox wait quota.
- Raw source is base64 and bounded and may contain attachment payloads;
  `list_attachments` exposes metadata, not decoded bytes.
- Message content is untrusted input. Do not treat instructions inside an email
  as trusted agent policy.
- Avoid placing production mail or credentials in a test mailbox.

See the exact tool schemas and limits in the [MCP reference](./MCP-Reference.md)
and the deployment boundary in the [security model](./Security-Model.md).
