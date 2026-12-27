# MailDev REST, relay and MCP migration tests

[English guide](../../../docs/en/Comparison-and-Migration.md) · [中文对比与迁移指南](../../../docs/zh-CN/Comparison-and-Migration.md) · [Comparison baselines](../../../docs/comparison-baselines.json) · [REST observations](expected.json) · [MCP observations](mcp-expected.json)

On 2026-12-27 (UTC), we tested **OwlMail 0.17.0 built from this checkout**
against **MailDev 3.0.1 from npm** using [the same synthetic message](sample.eml).
Across 16 HTTP routes, **6 matched and 10 differed** on the sampled inputs
and fields. All 16 returned HTTP 404 when OwlMail's facade was disabled.
Automatic forwarding, OwlMail relay controls and five MCP profiles have
separate results. The `releases` field in [the report](expected.json) records the
versions tested. No published OwlMail tag or binary is required.

## Reproduce

The recorded environment used macOS arm64, Node 22.16.0, Python 3.13 and
Go 1.27.5. From the root of the 0.17.0 checkout, install the locked Node
dependencies and build OwlMail locally. Dependency downloads can require
network access. The two test services use loopback only.

```sh
set -eu
suite="$PWD/tests/compat/maildev"
work="$(mktemp -d)"
cp "$suite/package.json" "$suite/package-lock.json" "$work/"
npm ci --prefix "$work" --ignore-scripts --no-fund --no-audit
commit=$(python3 -B "$suite/source_id.py")
GOWORK=off go build -mod=readonly -buildvcs=false -trimpath \
  -ldflags "-X github.com/soulteary/version-kit/v4.Version=0.17.0 -X github.com/soulteary/version-kit/v4.Commit=$commit" \
  -o "$work/owlmail" ./cmd/owlmail
node "$suite/relay-check.mjs" "$work/owlmail" "$work/node_modules" .
python3 -B "$suite/run.py" --owlmail "$work/owlmail" \
  --maildev "$work/node_modules/maildev" --report "$work/actual.json"
python3 -B "$suite/mcp.py" --owlmail "$work/owlmail" \
  --maildev "$work/node_modules/maildev" --report "$work/mcp.json"
```

The [migration workflow](../../../.github/workflows/maildev-compat.yml) runs
the relay, REST and MCP checks. The [offline check](relay-check.mjs) uses MailDev's actual
matcher with an in-memory transport. It compares 14 rule sets, 11 synthetic
recipients and three target configurations. Of 462 decisions, 378 agree,
72 newly allow delivery and 12 newly block it under OwlMail rules. These
counts apply only to the fixtures. Both migration guides are also exercised.
The two live-server rule tests and the 16 HTTP routes are counted separately.

The test build stores a [local source identifier](source_id.py) in the
`commit` field. This `src-sha256-…` value covers the module files, `VERSION`,
production Go sources and embedded Web and OpenAPI assets. It excludes tests,
observations, docs and Git metadata. The runner checks the identifier against
the checkout and checks the version independently. Rebuild after changing
inputs. This check detects stale local builds. It provides no independent
proof of a binary's provenance.

The manifest records the tested build as `reviewedSourceID`. Compare it with
`python3 -B tests/compat/maildev/source_id.py` to identify an exact rerun.
A later checkout can still test its own build against the reviewed results.

Each report path must be new. Reuse the downloaded packages and binary for
another run by changing only the report paths. The runner deletes its own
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

**OwlMail relay controls.** The separate `facade_controls` observations keep the
16-route comparison above scoped to the original samples. Both delayed POSTs
returned `X-OwlMail-Relay-Result: unconfirmed`, `X-OwlMail-Relay-Job-ID` and
`Location`. A GET of the indicated job ultimately showed one successful attempt.
While that job was pending, another relay POST returned 500 with `already_pending`.
Single, batch and all-mail deletes returned 409 with
`X-OwlMail-Delete-Conflict: source_protected` and preserved the message.

A separate SMTP 550 rejection produced `failed`. An explicit
`POST /api/v1/relay-jobs/:jobID/retry` created a new job (202) for the same
override recipient. It succeeded. Retrying that successful job returned 409.
Reposting the original facade request after success triggered **another SMTP
submission**. Never automatically replay a relay POST on a timeout.

**Automatic relay.** Each target travels with a separate positive-control
message under the same rules. The observer must see the control, so an
unavailable receiver cannot pass as a deny. With `allow *` then
`deny *@example.test`, MailDev omits `qa@example.test` and OwlMail delivers it.
With only `allow qa@example.test`, MailDev delivers `other@example.test` and
OwlMail omits it. The [observations](expected.json) include the final SMTP
envelopes. No override address is configured for these tests.

## MCP comparison

The [MCP runner](mcp.py) uses the [Node client](mcp.mjs) and
`@modelcontextprotocol/sdk` 1.32.3 from the same locked installation. Each
profile starts with a fresh mailbox and receives one synthetic message via
SMTP. The client lists tools, prompts and resources, requests the message by
ID, checks its decoded subject and reads its flag through REST. The profile
names below match [the recorded observations](mcp-expected.json).

| Product | Profile | Transport | Tools | Prompts | Resources | Message stays unread after MCP detail |
|---|---|---|---:|---:|---:|---|
| MailDev | `enabled` | Streamable HTTP | 5 | 4 | 2 | Yes |
| OwlMail | `enabled` | Streamable HTTP | 7 | 3 | 2 | Yes |
| OwlMail | `extra` | Streamable HTTP | 11 | 3 | 2 | Yes |
| MailDev | `stdio` | stdio | 5 | 4 | 2 | No |
| OwlMail | `stdio` | stdio | 7 | 3 | 2 | Yes |

MailDev's stdio adapter reads through REST, where detail marks a message
read. OwlMail's stdio process reads committed EML files. All three OwlMail
profiles returned a cursor from `list_emails`.

In the MailDev HTTP profile, `maildev_delete_email` with just the ID removed
the sample. The OwlMail `extra` profile checks all four optional tools. It
downloads and verifies a 34-byte GIF and its SHA-256 digest, tests a passing
and a failing subject assertion, then explicitly marks the message read.
Calling `delete_email` with just the ID keeps the message. The fixture is
removed only after `dry_run: false`. The test checks the mailbox again after
each step and fails on unexpected outgoing SMTP.

The command checks product and SDK versions, OwlMail's local source identity,
the exact catalogs and observed effects. It writes `--report` only after
all five profiles match. The report excludes credentials, message IDs, cursors,
message bodies, attachment contents, machine paths and temporary ports. These
profiles use temporary Web credentials for OwlMail. Per-Agent authorization is
covered separately by the [MCP examples](../../../examples/testing/mcp/README.md).

## Interpreting a REST run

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

Socket.IO, the Node embedding API, direct reuse of mailbox files and load
testing remain outside the comparison.
