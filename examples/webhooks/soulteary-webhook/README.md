# OwlMail 0.17.0 + `soulteary/webhook:runner-7.3.4`

Send one test email to OwlMail and watch [WebHook](https://github.com/soulteary/webhook)
verify the HMAC-SHA256 signature, map JSON fields to environment variables and
run `print-email.sh`. The script prints a summary without forwarding the email.

[Compose](compose.yaml) pins `ghcr.io/soulteary/owlmail:0.17.0` and
`soulteary/webhook:runner-7.3.4`. The runner supplies `/bin/sh` for the script
and BusyBox `wget` for the health check. UID/GID 65532 must be able to read the
hook template and script and execute the script.

## Terminal 1 — start the stack

Use Docker Compose, Bash, OpenSSL and curl 7.71+ with SMTP support.
Free host ports `1025` (SMTP) and `1080` (Web UI) and check that `9000` (WebHook)
is available. If the [quick start](../../../README.md) container is running,
use `docker stop owlmail` first. Stop any host OwlMail process using those ports.

From the repository root, run the following and keep Compose in the foreground.

```bash
cd examples/webhooks/soulteary-webhook &&
export OWLMAIL_WEBHOOK_SECRET="$(openssl rand -hex 32)" &&
test -n "$OWLMAIL_WEBHOOK_SECRET" &&
docker compose up
```

Both containers share the generated secret. The fallback in `compose.yaml`
is public and only for local demos. Compose waits for WebHook's `/health`
before starting OwlMail. All three host ports bind to `127.0.0.1`.
Use synthetic messages only. The demo enables `DEBUG` and `VERBOSE` and
logs may contain email data.

If WebHook reports `operation not permitted` for `/app/hooks.json.tmpl`,
check that the container engine can read the host directory. Run
`docker compose down` in the original directory. Copy `compose.yaml`,
`hooks.json.tmpl`, `print-email.sh` and `owlmail.json` together to a directory
shared with the engine, preserving the script's executable bit. In that
directory, repeat the startup commands above starting with `export`.

## Terminal 2 — send a test message

In a second terminal, check that OwlMail is ready.

```bash
curl --fail --silent --show-error --noproxy '*' --max-time 2 \
  --retry 10 --retry-all-errors --retry-delay 1 \
  --output /dev/null --write-out 'HTTP %{http_code}\n' http://127.0.0.1:1080/readyz
```

Wait for `HTTP 200`, then send one message.

```bash
curl --url smtp://127.0.0.1:1025 --noproxy '*' --crlf --max-time 10 \
  --mail-from monitor@example.test \
  --mail-rcpt ops@example.test \
  --upload-file - <<'MAIL'
From: monitor@example.test
To: ops@example.test
Subject: Demo alert
Content-Type: text/plain; charset=utf-8

The integration works.
MAIL
```

Open the [inbox](http://127.0.0.1:1080) and select **Demo alert**.
Check the `webhook` service output in terminal 1 for the hook invocation.
The script prints `event: email.received`, `title: Demo alert` and
`message: The integration works.` The [configuration editor](http://127.0.0.1:1080/webhooks)
can import and validate `owlmail.json`. Restart OwlMail to apply file changes.

## Stop and clean up

In terminal 1 press Ctrl+C, then run these commands in the example directory.

```bash
docker compose down
unset OWLMAIL_WEBHOOK_SECRET
```

The demo configures no persistent mail volume. Removing its container discards
the test inbox. If you stopped the quick start container, run `docker start owlmail`
and check `/readyz` again.

## How delivery works

- [`owlmail.json`](owlmail.json) posts JSON to `http://webhook:9000/hooks/owlmail`
  on the Compose network. The timeout is 5 seconds per attempt. Network errors,
  HTTP 408, 425, 429 and 5xx responses can trigger up to two retries. Real
  handlers should deduplicate on `X-OwlMail-Delivery-ID`.
- [`hooks.json.tmpl`](hooks.json.tmpl) checks the body-only `X-OwlMail-Signature`
  before running [`print-email.sh`](print-email.sh). Check both secrets and
  the exact request body if the script never runs. This compatibility signature
  does not prevent replay. New receivers should verify `X-OwlMail-Signature-V2`
  and reject stale timestamps and reused nonces.
- `OWLMAIL_WEBHOOK_MAX_CONCURRENCY=8` limits concurrent HTTP requests across
  all targets. Set it to `0` only if the receiver can handle unlimited concurrency.

## Run without containers

On an isolated test host, stop the Compose stack and open two shells in
`examples/webhooks/soulteary-webhook`. Set the same random `OWLMAIL_WEBHOOK_SECRET`
privately in both environments. With both binaries on your `PATH`, start WebHook
in the first shell.

```bash
export OWLMAIL_WEBHOOK_COMMAND="$PWD/print-email.sh"
export OWLMAIL_WEBHOOK_WORKDIR="$PWD"
webhook -template -hooks hooks.json.tmpl -verbose -debug
```

Start OwlMail in the second shell. Use a third shell for the readiness check
and test message above.

```bash
export OWLMAIL_WEBHOOK_URL='http://127.0.0.1:9000/hooks/owlmail'
export OWLMAIL_WEBHOOK_MAX_CONCURRENCY=8
owlmail -webhook-config owlmail.json
```

## Upgrade or roll back

Stop the previous stack first. Keep its shared secret, hook mapping and loopback
bindings. If you mounted a volume at `/app/mail`, back up the entire volume
while stopped. OwlMail 0.17.0 keeps the 0.15.5 storage format. To roll back,
restore the previous image or binary. See [0.17.0 upgrade and rollback](../../../docs/en/Release-0.17.0.md#upgrade-compatibility-and-rollback).

An authenticated HTTP reverse proxy can protect the Web UI. This does not
protect SMTP. Restrict port 1025 to a trusted interface or isolate it with
network policy, a firewall, or a private tunnel. Outside the demo, enable Web
Basic Auth, disable debug logging, restrict command paths and limit execution time.

[中文说明](README.zh-CN.md) ·
[Webhook forwarding reference](../../../docs/en/Webhook-Forwarding.md) ·
[WebHook-side integration guide](https://github.com/soulteary/webhook/blob/main/docs/en-US/OwlMail-Integration.md)
