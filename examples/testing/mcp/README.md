# Testing OwlMail with the MCP Go SDK

[English](README.md) · [简体中文](README.zh-CN.md)

This example connects a real MCP client to a compiled OwlMail binary. It
uses the Go SDK already pinned in `go.mod`, synthetic SMTP mail, ephemeral
loopback ports and an empty temporary mailbox per transport. It needs no
model, API key, existing mailbox or running OwlMail service.

## Read-only checks over both transports

From the repository root, use the Go version in `go.mod`. The following
commands build the current checkout and run both cases with the default seven
read-only tools.

```sh
(
  set -eu
  scratch=$(mktemp -d)
  trap 'rm -f "$scratch/owlmail"; rmdir "$scratch"' EXIT
  go build -mod=readonly -o "$scratch/owlmail" ./cmd/owlmail
  OWLMAIL_MCP_TEST_BINARY="$scratch/owlmail" \
    go test -count=1 -timeout=90s -run '^TestReadOnlyAgent$' -v ./examples/testing/mcp
)
```

To check an existing trusted build, substitute its absolute executable path
for `$scratch/owlmail` in the test command. The sample exercises the default
tools documented for [OwlMail 0.17.0](../../../docs/en/MCP-Reference.md).
Without `OWLMAIL_MCP_TEST_BINARY`, the live test skips. The
[CI job](../../../.github/workflows/integration-examples.yml) builds the
checkout and runs the same test with the Go race detector.

- **HTTP** starts an SMTP owner with authenticated Streamable HTTP at
  `/mcp`. The fixture generates disposable credentials.
- **stdio** starts an SMTP owner with HTTP MCP disabled and launches a
  separate `owlmail mcp-stdio` observer on the temporary mail directory.
  The observer scans committed EML files. It must obtain and consume its
  own cursor, even when another process reads the same files.

## What the read-only client verifies

[The client](agent_test.go) lists the seven tools and checks their read-only
annotations. For each delivery it captures the cursor with `list_emails`,
triggers SMTP, then calls `wait_for_email` with `after`, `run_id` and the exact
envelope `recipient`. It requires `matched: true`, `timed_out: false` and a
single unread `email` before calling `get_email`. It checks the local
`web_url` against the actual Web port and message ID.

| Scenario | Example instruction for an agent | Expected result |
|---|---|---|
| Registration | Check the verification host without visiting the link. Return only the OwlMail inbox link. | HTTPS host equals `accounts.example.test`. The reported inbox URL lasts only for this test. |
| Password reset | Verify the six-digit format. Report only whether it passed. | The client extracts and verifies the synthetic code in memory. |
| Invoice | Check the filename, type and SHA-256 of the expected invoice. | `list_attachments` reports `invoice.csv`, `text/csv` and the digest computed from the test fixture. |
| No new delivery | Capture a new cursor and wait one second without sending mail. | `matched: false`, `timed_out: true` and no `email`. |

The [outer fixture](fixture_test.go) independently verifies via REST that
all three messages remain unread. It stops the processes and discards the
temporary directory. The client never follows URLs in mail or requests
attachment bytes, raw MIME or a mailbox change. Mail is untrusted data.
Failure messages omit the mail, codes, credentials and verification URLs.
CI publishes no mailbox artifacts. This verifies SDK behavior, without
exercising an interactive agent's decisions.

See the [agent guide](../../../docs/en/AI-Agent-Testing.md) and
[delivery wait contract](../../../docs/en/Delivery-Waits-and-Test-Runs.md).

## Optional HTTP actions in OwlMail 0.17.0

Use OwlMail 0.17.0 or a trusted build with `-mcp-extra-tools`. The separate
`mcp-controlled` CI job runs [this client](controlled_test.go) against its own
temporary mailboxes. It never connects to an existing service.

Run the following from the repository root. To verify a candidate instead of
building, set `OWLMAIL_MCP_CONTROL_BINARY` to its absolute executable path first.
The final Go test uses the checked-out API source. Use the candidate's matching
revision for that step.

```sh
(
  set -eu
  scratch=$(mktemp -d)
  trap 'rm -f "$scratch/owlmail"; rmdir "$scratch"' EXIT
  if [ -z "${OWLMAIL_MCP_CONTROL_BINARY:-}" ]; then
    OWLMAIL_MCP_CONTROL_BINARY="$scratch/owlmail"
    go build -mod=readonly -o "$OWLMAIL_MCP_CONTROL_BINARY" ./cmd/owlmail
  fi
  export OWLMAIL_MCP_CONTROL_BINARY
  git rev-parse HEAD
  shasum -a 256 "$OWLMAIL_MCP_CONTROL_BINARY"
  go test -race -count=1 -timeout=120s -run '^TestControlledAgent$' -v ./examples/testing/mcp
  go test -race -tags integration_examples -count=1 -timeout=240s -run '^TestRunCleanupBoundaries$' ./internal/api
)
```

The client checks both `2026-07-28` and `2025-11-25` over authenticated HTTP.
The fixture enables exactly four extras with `-mcp-extra-tools` and verifies
all eleven tools. It requires HTTP 401 without credentials.

1. Validate the invoice with `check_email`. A deliberately wrong assertion
   must return `passed: false`. Use the `generated_file_name` from
   `list_attachments` with `get_attachment`, then verify size, bytes and
   SHA-256 in memory. Both messages must still be unread.
2. Use `mark_email_read` twice on the selected invoice. Verify its read
   state independently via REST.
3. Preview `delete_email` with just the ID. Require `dry_run: true`,
   `can_delete: true` and `deleted: false`. Cancel and verify the message
   still exists. Preview again, approve the displayed ID separately, then
   send that same ID with `dry_run: false`. Verify `deleted: true`, REST 404
   for the invoice and an unread control message.
4. Restart without extras. Require seven tools, rejection of all four
   disabled calls, and the same remaining mail.

[Delivery ordering](delivery_test.go) excludes an earlier matching message
and tests SMTP both before and during the wait. Restarting invalidates the
cursor. [Relay protection](relay_test.go) holds a loopback SMTP connection
before any recipient or data is accepted. A previously eligible deletion
must fail, a fresh preview must report `source_in_use`, and run cleanup
must return HTTP 409 with both messages intact. The [Go cleanup test](../../../internal/api/api_run_cleanup_limits_test.go)
checks `failed` and retries after a source lease ends. It also checks
`more_possible` across 1,001 messages in two batches.

## Interactive review

The automated client scripts cancellation and approval. To exercise the
same client at a terminal, run the following in this checkout.
Enter `cancel` at the first prompt. Check the second preview and enter its
exact synthetic message ID to approve. A different reply stops the test.

```sh
(
  set -eu
  scratch=$(mktemp -d)
  trap 'rm -f "$scratch/owlmail" "$scratch/mcp.test"; rmdir "$scratch"' EXIT
  go build -mod=readonly -o "$scratch/owlmail" ./cmd/owlmail
  go test -race -c -o "$scratch/mcp.test" ./examples/testing/mcp
  OWLMAIL_MCP_CONTROL_BINARY="$scratch/owlmail" OWLMAIL_MCP_INTERACTIVE=1 \
    "$scratch/mcp.test" -test.v -test.timeout=90s -test.run '^TestControlledAgent$/^2026-07-28$'
)
```

Before release, also run the read-only test above and the [three language
examples](../README.md) against the same candidate. Record the commit,
binary digest, discovered tool names, case results, elapsed time and
sanitized errors. Keep mailbox data, credentials and attachment bytes out
of logs. Record terminal decisions separately from any model evaluation.

## Two agents sharing one mailbox

Run the [two-client example](clients_test.go) with a local 0.17.0 build. The test chooses loopback ports and creates a temporary `-mcp-clients-file` containing only the digests of two random tokens and their client policies. Agents receive no Web credentials.

- `checker` uses `list_emails` and `check_email`. A direct attempt to mark the message as read is refused and the mail remains unread.
- `triage` uses `get_email` and `mark_email_read` for the same synthetic ID. The test operator checks the outcome independently over REST.

The sessions coexist on a shared inbox. The test runs with both `2026-07-28` and `2025-11-25`. Only tool permissions differ. Run the commands from the repository root.

```bash
work="$(mktemp -d)"
go build -mod=readonly -o "$work/owlmail" ./cmd/owlmail
OWLMAIL_MCP_CONTROL_BINARY="$work/owlmail" \
  go test -race -count=1 -timeout=90s -run '^TestIndependentAgents$' -v ./examples/testing/mcp
```
