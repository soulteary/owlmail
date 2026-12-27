# T16.0–T16.1 · Notification inventory and single-message rehearsal

[简体中文](delivery.zh-CN.md) · [Preflight](README.md) · [Revision pins](../../../examples/multiuser/u0/versions.json) · [Release criteria](../../../docs/en/Multiuser-Release-Readiness.md)

**Awaiting target evidence.** The lab uses `legacy`. The target versions, mode, consumers and delivery records remain unverified. The notification platform owner collects redacted evidence with Phorge and Gorge operators. This inventory requires no mode changes or mail submissions.

## Available paths and deployment materials

- **U2 lab.** Phorge calendar event → SQL queue in ephemeral MariaDB → scripted publication and mail workers in sequence → PHP adapter `u2-only` → synchronous Gorge `/api/mailer/send` → sole SMTP backend `owlmail-only` → OwlMail over implicit TLS. See the [configuration](../phorge/configure.php#L15-L31), [controller](../phorge/control#L19-L32), [database](../phorge/compose.phorge.yaml#L3-L6) and [delivery settings](../../../examples/multiuser/u0/prepare.py#L89-L107). The [lost acknowledgement control](../Notifications.md) called Gorge directly and observed one DATA submission. Lease recovery remains untested. Keep this regression.
- **Native delivery.** Phorge commits mail and `metamta_gorgeoutbox` together → worker relays to taskqueue → `GorgeMailDeliveryWorker` prepares a snapshot via Conduit → `GorgeMailSubmitWorker` checks recipient authorization and silent mode → mailer records `gorge_mail_delivery` and `gorge_mail_attempt` and submits over SMTP. The worker applies increasing result revisions to PHP. A separate projector retries pending updates. Correlate each stage by `deliveryID` and verify the actual inbox copy separately. See the [native protocol](https://github.com/soulteary/gorge/blob/e9ca3b7af2cc8914207fc22ffb499f5069d3364c/docs/modules/mailer.md#L161-L198).
- **Template limits.** The Phorge [production overlay](https://github.com/soulteary/phorge/blob/e2eab00eb21ee9ff04b66b27ea835673f3e6027b/docker-compose.production.yml#L111-L133) migrates in `legacy` before a mail configuration job publishes `native`. Check the effective producer configuration. The Gorge [demo](https://github.com/soulteary/gorge/blob/e9ca3b7af2cc8914207fc22ffb499f5069d3364c/deploy/compose/demo/docker-compose.demo.yml#L210-L230) uses unauthenticated plaintext SMTP. Exclude that route from multiuser deployments. Record [scheduled triggers](https://github.com/soulteary/gorge/blob/e9ca3b7af2cc8914207fc22ffb499f5069d3364c/docs/modules/scheduler.md#L1-L15) separately from mail consumption.

## T16.0 · Compare the lab and the mock

Run `python3 -B tests/multiuser/preflight/inventory_mock.py` at the repository root. [The inventory](inventory_mock.py) checks the reviewed lab files, then reconciles the [rotated routes](identity.md) with the existing offline ledger. In `tasks["T16.0"]`, compare the three separate scopes.

| Field | Interpretation |
|---|---|
| `u2` | The lab used `legacy` and scripted SQL workers. It did not exercise the deployed native ledger. |
| `simulation` | SIM-01 models `native` with a single primary and a single TLS backend. The two active routes received four business notifications each under `explicit-history`. Counts exclude the older invitation, To/Cc control and comparison policy. |
| `target` | The effective delivery mode is unknown (`null`). No target investigation, approval or scheduled migration took place. |

Use `conditional_work` only for confirmed gaps. N01 covers migrations and the outbox. N02 covers automatic consumers, leases and Conduit. N03 covers the ledger, projection and sole TLS destination. N04 covers monitoring and cutover. If the target only has `legacy`, record `T16.0.native_gap` and update the inventory after integration. If `native` is already in use, verify its actual operation before scheduling T16.1. Neither the lab nor the simulation schedules any of these tasks.

## T16.1 · SIM-Orchard single-message rehearsal

From the repository root run `python3 -B tests/multiuser/preflight/rehearse.py`. The [model](delivery_mock.py) accepts only [SIM-01](mock.json) and the two fictional routes verified in the identity step. It follows the U0 `native` contract without starting upstream services or opening HTTP, SMTP or TLS connections. This exercise provides no target acceptance evidence.

1. At step 4 of the [identity scenario](identity.md), `SIM-A` invites `SIM-B` to a calendar event. Trace only the notification to `b@orchard.test` in the controlled domain `SIM-Domain`.
2. Assume a running scheduler drives `SIM-Queue` and `SIM-Worker` leases tasks. Mail, outbox and ledger share the `SIM-Meta` primary.
3. Expected aliases run from `SIM-Event-01` → `SIM-Mail-01` → `SIM-Outbox-01` → `SIM-Task-01` → `SIM-Delivery-01` (attempt 1) → `SIM-Copy-B-01`.
4. SMTP uses only `SIM-Owl` over implicit TLS with no external fallback. Verification mail travels separately. Check B's single copy against the event marker and ICS digest.
5. The [delivery ledger revisions](https://github.com/soulteary/gorge/blob/e9ca3b7af2cc8914207fc22ffb499f5069d3364c/go/internal/mailer/delivery.go#L69-L149) in this example are `prepared=0`, `submitting=1` and `accepted=2`. If PHP updates stop after acceptance, expect logs to show terminal `revision=2` applied on recovery and `projectionPending` moving from `true` to `false`. SMTP attempts stay at one.
6. If logs exist but the ledger is missing, pause for reconciliation. If the mode is `legacy`, record only the synchronous result. Both cases leave native acceptance open.

**Observable results.** Separate tables in a temporary SQLite database model the queue, ledger and recipient. A background thread checks schema, version, recovery support and the sole target. It leases work only after the mail and outbox transaction commits. One job combines preparation and submission, checking the lease, silent policy and recipient authorization before submission. After acceptance, the database closes, reopens for simulated PHP writeback, then reopens again to read the body and ICS digests. Expect `copies=1`, `attempts=1`, `projection_revision=2` and `live_delivery=false`. The temporary directory is removed on exit.

[Negative tests](test_delivery_mock.py) cover missing migrations or recovery capability, producer rollback, duplicate claims, expired leases, silent mode, changed authorization, wrong backends and stale revision replay. CA, hostname, system account, actual lease takeover and cross-service failures still require target verification.

## Missing target evidence

Record the environment alias, available window, reviewer and evidence references. Exclude credentials, connection strings, real addresses, mail content and expanded configurations.

| Owner | Evidence to verify |
|---|---|
| Phorge operations | Paired revisions, running artifact digests and unchanged Gorge source. Effective `metamta.gorge-delivery-mode`, notification permissions, PHP adapter, ownership and backlog of old tasks. |
| Scheduling | Taskqueue backend, consumers and replica counts, leases and renewals, retry and recovery windows, Conduit and silent policy. Supply worker readiness and actual lease records. Include trigger ownership if used. |
| Database and Gorge operations | Outbox, delivery, attempt and recovery migrations. Confirm PHP, `GORGE_MAILER_DELIVERY_DSN` and `GORGE_WORKER_MAIL_OUTBOX_DSN` use the same instance's `metamta` primary. Check `/api/mailer/delivery-capabilities` for `schemaVersion=1` and `recovery=true`, read-only delivery lookup, `projectionPending` backlog and PHP update visibility. |
| Mail operations and business owner | Sole OwlMail target, allowed domains, CA and hostname, implicit TLS, delivery-only account and egress controls preventing fallback. Confirm separate verification mail, receipt evidence and a reconciliation owner. |

## Completion and follow-up

T16.0 requires an evidenced target topology, differences and an owner for each gap. Leave it pending while the target mode is unknown. A confirmed synchronous-only deployment can complete the inventory while T16 remains open.

If native delivery is absent, estimate four tasks. Rehearse queue and mail migrations, connect the consumers and Conduit, verify the sole SMTP route with ledger and projection, then exercise a synthetic event in T16.1. The harness only creates events, waits and collects evidence. Check intended recipients and copies independently of the [four legacy tasks](../phorge/events.php#L98-L101).

Automatically retry only temporary failures with confirmed nonacceptance. Repair pending PHP updates for `accepted` mail without resending. Preserve `unknown` attempts for manual reconciliation against receipt evidence. Unresolved cases block approval. On rollback pause new work and retain the original consumers to drain or reconcile native deliveries. See [Phorge cutover and rollback](https://github.com/soulteary/phorge/blob/e2eab00eb21ee9ff04b66b27ea835673f3e6027b/DOCKER.md#L568-L619) and [Gorge read-only inspection](https://github.com/soulteary/gorge/blob/e9ca3b7af2cc8914207fc22ffb499f5069d3364c/docs/modules/mailer.md#L250-L276).
