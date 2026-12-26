# Testing recipes

These recipes assume OwlMail is reachable at `http://127.0.0.1:1080` and SMTP
at `127.0.0.1:1025`. Use a unique recipient for every scenario.

## Registration verification

1. Start a bounded `wait_for_email` call for the unique recipient, or begin a
   REST poll filtered by `to`.
2. Submit the registration request to the application.
3. Assert the subject and sender.
4. Fetch the message detail and extract the URL or code from `text`.
5. Open the URL against the application and assert the account transition.

For an AI client, the `registration_verification_email` MCP prompt performs the
read-only mail portion of this flow.

## Password reset

Use a recipient unique to the test and a subject filter specific enough to
exclude registration mail. Assert that the reset URL belongs to the expected
application origin before opening it. Never send real credentials or customer
addresses to a test inbox.

## Attachment delivery

1. Count the `attachments` returned by `GET /api/v1/emails/:id`. Treat `null` as an empty array.
2. To check the bytes, URL-encode each `generatedFileName` as one path segment and use it
   for `:filename` in `GET /api/v1/emails/:id/attachments/:filename`. Check the response
   type, byte count and SHA-256 of the downloaded content.
3. For a server-side check, send an `attachments` array to `POST /api/v1/emails/:id/check`.
   Each entry takes the original `filename` (the detail response’s `fileName`) and the expected
   `sha256`. Inspect `passed`. Each name must match exactly one attachment. For duplicate
   names, download each file as in step 2.

MCP `list_attachments` returns metadata and digests. Authenticated HTTP instances can also enable
`get_attachment` to read the bytes.

## Exact MIME source

Use `GET /api/v1/emails/:id/source` when the test concerns headers, MIME
boundaries, transfer encoding, or DKIM input. HTML returned in message detail is
sanitized and is therefore the right target for display tests, not exact-source
tests.

## Negative delivery

To verify that an application does not send mail, poll with a unique recipient
until a short, explicit deadline and assert `total == 0`. An MCP
`wait_for_email` timeout is a normal result (`timed_out: true`), not proof that
all future delivery is impossible.

## Parallel suite isolation

Derive the address from suite, worker, and test IDs:

```text
checkout+<run-id>-<worker-id>-<test-id>@example.test
```

Match the full address. Do not clear a shared inbox. Prefer a disposable
container per CI job and delete only messages created by that job.

## Restart recovery

Mount a temporary mail directory, send a message, stop OwlMail cleanly, restart
with the same directory, and assert the message is still queryable. Do not run
two writable OwlMail instances against one directory. A separate `mcp-stdio`
process is read-only and can inspect committed EML files.

## Webhook handoff

Use the runnable [webhook examples](../../examples/webhooks/README.md). Treat
delivery as at least once, deduplicate by `X-OwlMail-Delivery-ID`, and assert
signatures before processing. SMTP acceptance means the durable local outbox
handoff succeeded; it does not mean every remote target already returned 2xx.

## Relay testing

Native, legacy and MailDev-compatible routes all submit durable relay jobs.
The native `POST /api/v1/emails/:id/actions/relay` returns HTTP 202 with the job URL
in `data.statusUrl` and the `Location` header.
Legacy routes keep their response format and provide the job URL in `Location`.
The MailDev facade waits for completion and includes `Location` and `X-OwlMail-Relay-Job-ID`.
A wait timeout can return HTTP 500 even if the job later succeeds. Check the job
before retrying. Recovery is at least once, so the receiver must tolerate duplicates.

See [Integration testing](./Integration-Testing.md) for the base lifecycle and
the [API reference](./API-Reference.md) for exact response shapes.
