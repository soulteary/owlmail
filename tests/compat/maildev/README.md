# MailDev REST migration tests

[English guide](../../../docs/en/Comparison-and-Migration.md) · [中文对比与迁移指南](../../../docs/zh-CN/Comparison-and-Migration.md) · [Release pins](../../../docs/comparison-baselines.json) · [Reviewed observations](expected.json)

Run two published versions against [the same synthetic message](sample.eml).
The 2026-12-26 run found **6 matching and 10 differing cases** across the
16 HTTP routes. A match applies only to the fields and inputs below. The two
automatic relay rules are separate tests. All 16 routes returned HTTP 404
when OwlMail's facade was disabled.

## Reproduce

Use Node 22.16.0, npm 10.9.2, Python 3.13 and Go 1.27.5 for the recorded
environment (macOS arm64). From the OwlMail checkout run the commands below.
The build uses the fixed release tree even if your main checkout has local
changes. Package installation, cloning and the Go build may require network
access. Tests use loopback only.

```sh
set -eu
suite="$PWD/tests/compat/maildev"
work="$(mktemp -d)"
cp "$suite/package.json" "$suite/package-lock.json" "$work/"
npm ci --prefix "$work" --ignore-scripts --no-fund --no-audit
git clone --depth 1 --branch v0.15.6 https://github.com/soulteary/owlmail.git "$work/src"
commit=2701dd8c19bf2771d33e14cdb8fc15f62b465beb
test "$(git -C "$work/src" rev-parse HEAD)" = "$commit"
(
  cd "$work/src"
  GOWORK=off go build -o "$work/owlmail" \
    -ldflags "-X github.com/soulteary/version-kit/v4.Version=v0.15.6 -X github.com/soulteary/version-kit/v4.Commit=$commit" \
    ./cmd/owlmail
)
python3 -B "$suite/run.py" --owlmail "$work/owlmail" \
  --maildev "$work/node_modules/maildev" --report "$work/actual.json"
```

The report path must be new. Reuse the downloaded packages and binary for
another run by changing only the report path. The runner deletes its own
temporary mailboxes and stops its child processes. The build directory stays
available for inspecting the report. No installed MailDev service, external
SMTP account, Docker daemon or Python dependency is required.

To check the comparison logic without starting either service, run
`python3 -B -m unittest discover -s tests/compat/maildev`. This checks
snapshot drift, partial observations, missing controls and redaction.

[MailDev starts via the npm package's Node API](start-maildev.mjs), with a
dedicated directory and no CLI configuration discovery. OwlMail runs as a
separate binary. The [test harness](servers.py) checks each child PID and
listener before making requests. Both bind to `127.0.0.1` on independent
ports. The HTTP client does not follow redirects or use a proxy. The
SMTP observer records recipients, discards DATA and never forwards mail.
The tests clear only their own temporary inboxes.

## Observed differences

| Method and route | Result | Observation |
|---|---|---|
| `GET /api/email` | known_difference | The sorted and filtered IDs agree. JSON headers, envelope fields, plain-text line endings and timestamps differ. |
| `GET /api/email/summary` | known_difference | Counts and ordering agree. MailDev emits empty address names and millisecond timestamps. OwlMail omits empty names and zero fractional seconds. |
| `GET /api/email/:id` | known_difference | Both mark read once and decode the subject and Reply-To. MIME headers and CID representation differ. |
| `GET /api/email/:id/html` | known_difference | MailDev wraps a full HTML document with an inline data URL. OwlMail returns a fragment referring to an attachment path. Content-Type parameters differ. |
| `GET /api/email/:id/source` | known_difference | The 1,172 bytes agree. MailDev omits Content-Type. OwlMail sends `application/octet-stream`. |
| `GET /api/email/:id/download` | match | Identical EML bytes, MIME type, normalized disposition and missing-ID result. |
| `GET /api/email/:id/attachment/:filename` | match | Inline image and both distinct same-name files agree by generated name, bytes and MIME type. Missing IDs and parts return 404. |
| `DELETE /api/email/:id` | known_difference | Deletion and repeat give 200 then 404. While waiting for downstream DATA acknowledgment, MailDev returns 200 and OwlMail returns 409. |
| `POST /api/email/delete` | match | Duplicate and unknown IDs, repeated deletion and invalid body agree. |
| `DELETE /api/email/all` | match | Both return true twice and leave zero messages. |
| `PATCH /api/email/read-all` | match | Both return 2 then 0. Unread count remains zero. |
| `POST /api/email/:id/relay` | known_difference | Accepted envelope agrees. Job headers, error text and delayed acknowledgment behavior differ. |
| `POST /api/email/:id/relay/:relayTo` | known_difference | The override reaches both receivers. MailDev also changes stored `to` in the running process. OwlMail preserves it. |
| `GET /api/config` | known_difference | MailDev reports 1025 for both OS-assigned and explicitly selected ports. OwlMail reports the actual SMTP port. |
| `GET /api/healthz` | match | Both return JSON true. |
| `GET /api/reloadMailsFromDirectory` | known_difference | Both recover the same messages and attachments. A newly imported plain EML is read in MailDev and unread in OwlMail, including after restart. |

**Slow relay.** The observer delays its final DATA response for 32 seconds.
OwlMail's outgoing DATA timeout is set to 45 seconds so the facade's 30-second
wait expires first. MailDev still waits and returns 200 after acknowledgment.
OwlMail returns 500 before acknowledgment, then its job succeeds. Check the
job before retrying. HTTP 500 alone cannot establish non-delivery. The
native OwlMail controls verify 202 and successful job completion separately
for both destinations. Native detail reads leave the unread count unchanged.

**Automatic relay.** Each target travels with a separate positive-control
message under the same rules. The observer must see the control, so an
unavailable receiver cannot pass as a deny. With `allow *` then
`deny *@example.test`, MailDev omits `qa@example.test` and OwlMail delivers it.
With only `allow qa@example.test`, MailDev delivers `other@example.test` and
OwlMail omits it. The [observations](expected.json) include the final SMTP
envelopes. No override address is configured for these tests.

## Interpreting a run

The [runner](run.py) preserves JSON types, array order, status codes, selected
response headers and fixed sender dates. It maps generated message IDs to
logical fixture names and redacts instance paths, ephemeral ports and job IDs.
It checks product versions independently and compares attachment digests.
Every raw-source and EML download must also equal the input bytes after CRLF
normalization. Repeated delivery, changed errors and additional JSON fields in
the recorded responses all fail the comparison.

- `match` means both responses agree on the sampled observations.
- `known_difference` means each side matches its own reviewed observation.
- `new_difference` means a recorded value changed. Review the new file against
  `expected.json` and investigate before updating any baseline.
- `not_run` means a comparison could not be completed. An interrupted run
  saves the completed observations when `--report` is set and exits with
  an error. Missing observations do not count as passes.

The suite covers the documented REST samples and selected SMTP behavior.
Socket.IO, the Node embedding API, MCP tools, direct reuse of mailbox files
and load testing remain outside the comparison.
