# Integration testing examples

Run these commands from the repository root against an isolated, disposable
OwlMail instance. The examples use standard libraries and synthetic addresses.
Leave outbound delivery disabled.

The [MCP Go SDK examples](mcp/README.md) cover the default read-only workflow
and optional HTTP actions in OwlMail 0.17.0. They start disposable
instances and need no Compose service.

## Start the stable release

[Compose](compose.yaml) pins [OwlMail 0.17.0](../../docs/en/Release-0.17.0.md),
publishes SMTP and HTTP on loopback and waits for `/readyz`. For exact
reproducibility, replace the image tag with its verified manifest digest.

```bash
docker compose -f examples/testing/compose.yaml up -d --wait
```

The [integration workflow](../../.github/workflows/integration-examples.yml)
instead builds the checked-out source with `go build ./cmd/owlmail`. The
[0.11.1 release notes](../../docs/en/Release-0.11.1.md) describe when the
cursor, run filtering and content checks shipped.

## Wait for a test run and verify its content

Choose Node.js 18+, Python 3.10+ or the Go version in `go.mod`.

```bash
node examples/testing/javascript/run-check.mjs
python3 examples/testing/python/run_check.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestRunCheck$'
```

1. Save a delivery cursor before sending two messages to the same recipient
   with the same subject and different `X-OwlMail-Run-ID` headers.
2. Wait for each run using `after`, `run_id` and the exact SMTP envelope
   `recipient`. Check `timed_out`, the returned message and `/check`'s `passed`.
3. Exercise two HTTP 200 failure cases. Waiting for two messages from run A
   times out with one partial match. Checking A for B's text fails.
4. Delete run A, verify B again, then delete B. Each cleanup must report
   exactly the expected ID, an empty `failed` list and `more_possible: false`.

Run IDs group mail within a shared inbox. They provide no access control.
An unexpected failure exits nonzero and can leave test mail for inspection.
Discard the instance after testing. See the [wait contract](../../docs/en/Delivery-Waits-and-Test-Runs.md).

## Poll when the application cannot set a run header

```bash
node examples/testing/javascript/email-test.mjs
python3 examples/testing/python/email_test.py
OWLMAIL_RUN_INTEGRATION_TEST=1 go test ./examples/testing/go -v -count=1 -run '^TestCapturedEmail$'
```

These examples poll with a deadline, using a unique recipient and subject.
If SMTP accepted the message but polling failed before returning its ID,
cleanup looks up that recipient and subject again. No example clears the inbox.
Both Go tests require the opt-in variable so ordinary `go test ./...` runs offline.

## Override the endpoints or stop Compose

For another isolated instance, set the same variables in any language.

```bash
TEST_SMTP_HOST=owlmail \
TEST_SMTP_PORT=1025 \
TEST_MAIL_API=http://owlmail:1080 \
node examples/testing/javascript/run-check.mjs
```

```bash
docker compose -f examples/testing/compose.yaml down
```

See [Integration testing](../../docs/en/Integration-Testing.md) and the
[testing recipes](../../docs/en/Testing-Recipes.md) for more scenarios.
