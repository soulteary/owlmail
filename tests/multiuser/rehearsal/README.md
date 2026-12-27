# SIM-01 identity, history, notification and recovery rehearsal

[简体中文](README.zh-CN.md) · [Identity T02.1](identity.md) · [History T02.2](copies.md) · [First delivery T16.1](delivery.md) · [Two recipients T16.2](calendar_delivery.md) · [Delivery faults T16.3](fault_review.md) · [Delivery path review T16.4](withdrawal.md) · [Recovery T17.1](recovery.md) · [Candidate freeze T17.2](freeze.py) · [Write pause and rollback T17.3](cold_checkpoint.py) · [Cross-stage evidence T17.4](cross_review.py) · [Opening and release decision T17.5](maintainer.py)

Start in the repository root. Only the [existing SIM-Orchard inventory](../preflight/mock.json) is accepted. Standalone remains the public default and multiuser startup stays closed. This exercise cannot approve or publish a build.

## Offline checks

Use Python 3.9+ with its standard library. CI runs these checks without executables, network access or accounts.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal
```

The first command prints JSON. `offline` includes the 32 identity decisions, the [eight-stage policy comparison](policies.md), SQLite worker and MIME checks and the original recovery model. The receipt, five P05 observations, seven sample messages and calendar digest must agree. The executable labels, storage and clock in `offline.T17.1` are simulated. Failures return a nonzero code without printing private paths or raw mail.

## Optional local processes

Use a dedicated, isolated host. The lab trusts loopback as its synthetic proxy. Install Python with SQLite, TLS and SMTP support, OpenSSL with `req -addext` and Apache `htpasswd` with bcrypt. Use a temporary directory that allows execution. The service binds only to `127.0.0.1`. Each run creates a temporary system account, a self-signed certificate and new storage, then removes them. Keep existing mail and production credentials outside the lab.

1. Use the `gated` directory of the [P02 isolated pair](../candidate/build-pair.md). Set `P02_DIR` to the absolute directory containing `manifest.json`. Rebuilding P02 requires a Git repository with the `v0.16.0` tag.
2. Build the candidate in the separate P04 review source tree with Go 1.27.5 and cached dependencies. Choose `darwin` for macOS ARM64 and `linux` for Linux ARM64 or the volume test. The [pinned executable checks](loopback.py) exclude the dual-policy P02 candidate and ordinary development builds.

```sh
platform=darwin
private=$(mktemp -d)
CANDIDATE="$private/p04-$platform-arm64"
GATED="$P02_DIR/gated/owlmail-$platform-arm64"
CGO_ENABLED=0 GOOS="$platform" GOARCH=arm64 GOWORK=off GOPROXY=off GOTOOLCHAIN=local \
  go build -mod=readonly -trimpath -buildvcs=false \
  -ldflags "-s -w -X github.com/soulteary/version-kit/v4.Version=0.16.0-p04-review" \
  -o "$CANDIDATE" ./cmd/owlmail
```

Run on a matching ARM64 host under a non-root account.

```sh
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

With a local Linux ARM64 container engine, the following command runs the same check on a new named volume. The tool image build may download Alpine dependencies. The test runs with external networking disabled as UID/GID 1000. The harness removes its volume and image on exit. Use a private test engine and keep its images local.

```sh
python3 -B tests/multiuser/volume.py --sim-01 --candidate "$CANDIDATE" --gated "$GATED"
```

## Reading the result

- `loopback.T02.1` observes how OwlMail handles synthetic assertions. Both first logins expose zero messages. `after_delivery` checks B's existing access to the same notification.
- `loopback.T16.1` follows one independently consumed task over implicit TLS. `SIM-Delivery-01` maps to `SIM-Copy-B-01`. Projection recovery sends no additional mail. Six STARTTLS messages complete the original fixture. The scheduler, directory, proxy and PHP projection are simulated.
- `loopback.T02.2` runs only `explicit-history`. [Ten storage checkpoints](copies.md) track actual IDs and raw bytes. [Two offline backups and three operator records](routes.md) show A moving to A2 and B receiving future mail at A's original address. B's original address stays blocked. The comparison policy `verified-email` stays offline and must fail to start in P04.
- `loopback.T17.1` compares restore, restart and independent rollback. Each run reads the mail and operator evidence again, authenticates to SMTPS and issues `NOOP`.
- `loopback.T17.3` follows a write pause through cold backup, restore, restart and independent rollback. One later delivery remains offline and unavailable to the user.
- `loopback.T17.4` checks identity, delivery, candidate and recovery records on one platform. Combine the two platform reports separately below.
- `loopback.T17.5` separates the written choice, authorization scopes and hypothetical paths. The only current choice is to keep the gate closed.
- Timings cover only the lab and its temporary storage. Expect `target_tested=false`, `pilot_approved=false`, `release_approved=false` and `public_gate=keep_closed`. Independent control, deployed scheduling, storage, operators and recovery objectives still need target evidence.

## Reviewing T02.2

The first checkpoint reads storage before either personal mailbox exists. The next nine check both personal lists, individual messages and raw access to hidden copies. After reassignment the lab checks unverified original addresses and verified new addresses separately. IDs must match within each user's views. B cannot list or retrieve old mail sent to A's original address.

| Check | JSON path | Expected result |
|---|---|---|
| Policy comparison | `offline.T02.2.policies` | Primary policy gives A and B two messages each and isolates three. The comparison has historical continuity evidence and ends with four for A, three for B and none isolated |
| Personal views | `loopback.T02.2.access` | 0/0 at binding, 1/1 on first restart and on both sides of reassignment, 2/2 after final restart. Hidden messages return 404 |
| Route revisions | `loopback.T02.2.audit.transitions` | Both original routes advance from 2 to 3. A's original route then advances from 3 to 4. Both backups match the original snapshots |
| Per-copy evidence | `loopback.T02.2.history.copies` | `SIM-Copy-A-01` keeps revision 2 and its original owner A. `SIM-Copy-B-02` reaches B on the same route at revision 4 |

The original history model records A's first new message before B's. The joint rehearsal preserves the T16.1 sequence, checking B's calendar delivery before adding A's sample. Both arrive before the first restart. Matching uses the sample label, recipient route and body digest independently of wall-clock time.

## Reading T02.3

Read the four records in [mailbox reviews](participants.md) and [identity and proxy owners](authority.md), then check the scope and retest rules in [independent review](scope.md).

- `offline.T02.3.scope` covers this `SIM-01` run and `SIM-Config1` only, with two simulated users, three sample routes and `explicit-history`. The simulated assertion lasts 24 hours. It grants no approval period for a target deployment.
- `loopback.T02.3.scope` must match the offline scope apart from its source label. The runner checks the two participants, both owner records and four preceding tasks. `sources` and `review_sha256` support reproducibility and carry no signatures.
- `historical_controls` retains the original nine negative cases. `blocked_controls` lists twelve rejected inconsistencies. `scope.retest_by_change` maps five groups of retest rules to 24 changes.
- `decision.target=not_signed`. Verify identity and proxy behavior in an authorized environment and collect actual participant, owner and independent reviewer records separately.

## Reviewing T16.2

After T02.3 and T16.1 pass, start with new mail, control and simulated outbox databases using the two reassigned routes. The seven earlier samples stay outside this store. Use only the original E series for `explicit-history`. Before and after first login, publish one private event per user and one shared event. Six events produce eight notifications with eight ICS files. One separate To/Cc control creates two copies without attachments.

| Where to look | What to check |
|---|---|
| `offline.T16.2.calendar` | [Event and outbox records](calendar_delivery.md) link publication, message, lease, single attempt, receipt and revision 2 writeback |
| `loopback.T16.2.checkpoints` | [Storage checks](notification_store.py) cover both routes, binding audits and seven stages. Visible counts go from 0/0 at first login to 2/2 after the second series and 3/3 with the control |
| `loopback.T16.2.personal` | [Personal API](personal_notifications.md) checks bodies, original messages, ICS, ZIP and access. Read counts become 1/0. Deleting A's shared copy leaves 2/3 visible. Removing A's control leaves 1/3 |
| `loopback.T16.2.browser` | Append `--browser` to the local command for the optional [two-user browser check](browser_notifications.md). A skipped observation is `null` |
| `loopback.T16.2.final` | Stopped and restarted stores have eight copies. Four remain isolated, one belongs to A and three to B. Check the seven remaining calendars and removal of both deleted copy directories |

The original MIME retains the fictional `orchard.test` domain. Local envelopes use the T02.3 mapping to `example.test`. Routes in the new store start at revision 1 and reach 2 at binding. Match the two identical control messages by raw digest and individual envelope recipient.

Inside `calendar`, the review and first delivery checksums reference the offline inputs. The outer `loopback.T16.2` also references this platform's T02.3 and T16.1. With `local_process=true` the local program ran, while upstream services remain simulated and `target_tested=false`. Public CI runs offline checks only.

## Reviewing T16.3

The joint command runs this exercise after T16.2. For the offline fault tests alone, run `python3 -B -m unittest discover -s tests/multiuser/rehearsal -p 'test_fault*.py'`. The local run starts with a new store, binds A to A2 and B to A's former address, and excludes all eight retained business copies.

| Result | What to check |
|---|---|
| `offline.T16.3.recovery` | [Scheduler ledger](fault_ledger.md) reopens each SQLite case and checks leases, retries, committed snapshots, projection and archival |
| `loopback.T16.3.transport` | [Delivery boundaries](fault_transport.md) separate local observations from simulated failures. Seven of the fourteen main attempts submit DATA and receive 250 |
| `loopback.T16.3.receiver` | [Receiver checks](fault_inbox.py) compare personal views after each attempt, verify raw mail, calendars, envelope and ownership at rest, then restart. A has no messages and B has seven |
| `offline.T16.3.review` | [Independent reconciliation](fault_review.md) preserves the original `unknown` states alongside separate simulated decisions. Check the main differences and the blocking control separately |

The twelve main `cases` contain 148 timeline entries. The separate `unresolved_control` contains twelve. F06 and F07 have one stored copy each. F08 has explicit simulated evidence of rejection. F13 also has no copy but lacks rejection evidence and must stay isolated. Each of these four deliveries has one attempt and no automatic resend.

The simulated lease, retry delay, stale submission threshold and observation window are 15, 30, 120 and 180 seconds. These are model times. The local exercise leaves system networking, deployed schedulers and production data untouched. The optional `--browser` flag still applies only to T16.2. Deployment tests, human review and any resend authorization remain separate.

## Reviewing T16.4

The [delivery review](delivery_decision.py) binds T02.3, T16.1, T16.2 and T16.3 from the same joint run. It checks SIM-U0 version references and the [historical withdrawal](../preflight/delivery_review.py). Count eight notifications under `explicit-history`. The historical total of sixteen also covers the offline comparison policy.

| Result | What to check |
|---|---|
| `offline.T16.4.drill` | [Pause and withdraw](withdrawal.md) blocks creation and claims. After reopening, only one future item takes the legacy path. Four existing items keep their native owners and IDs. Both pending writebacks clear |
| `loopback.T16.4.sources` | Local program and prerequisite digests. The review checks fourteen receiver observations and seven copies. F13 runs separately offline |
| `loopback.T16.4.roles` | [Three synthetic records and duty assignments](delivery_roles.md) reference the same evidence. F06 and F07 have receipts and F08 has rejection evidence. All three remain `unknown`. F13 blocks its own decision and gets no review records |

To recompute the evidence digest with `signoff._digest`, omit `roles`, `evidence_sha256` and `review_sha256` from T16.4. Each role must cite this digest. To recompute the complete record digest, omit only `review_sha256`. Compute each platform separately since programs and observations differ.

This step uses temporary SQLite stores and sends no additional SMTP messages. The actual scheduler, fallback approval, deployed sources, duty coverage and human review still require separate verification. Expect `target=not_signed` and `live_switch=false`.

## Reviewing T17.2

Run the joint command above from the repository root. The [candidate review](freeze.py) checks T02.3, T16.4, T17.1 and their prerequisites from the same run. `offline.T17.2.historical` retains the T17.0 text fixtures. The separate `lab_profile` records the expected build recipe and program hashes. Offline mode runs no binaries or services.

After building P04 from the isolated review tree as described above, read both programs with Go. Set `platform` to `darwin` or `linux`. This inventory checks the executable hashes, toolchain, platform and absence of test tags without executing either binary. P04 uses `-buildvcs=false`. Bind its revision and tree in a separate source manifest and compare a fresh rebuild.

```sh
python3 -B tests/multiuser/rehearsal/freeze_manifest.py --platform "$platform/arm64" --candidate "$CANDIDATE" --gated "$GATED"
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p 'test_freeze*.py'
```

`loopback.T17.2.observed_program` records the pair actually run on this host. The [concurrent sample](freeze_load.py) uses fresh storage for `load_result`. Four waves of two senders each submit a 64 KiB attachment to both A and B over STARTTLS. Check all sixteen copies from eight transactions for exact contents, attachments, unread state, denial of cross-mailbox reads and stability across restart. Submission time includes connection, TLS and authentication. File sizes are sampled after each wave. This local sample cannot establish deployment capacity or timeout thresholds.

Run the [personal API, directory and browser checks](api_check.md), [native image and OCI checks](image_check.md) and [standalone upgrade and independent rollback](standalone_check.md) separately. Match each result to its platform and program digest. Distinguish the released binary, P02 control, P04 lab build and any final release candidate. Expect `release_candidate_frozen=false`. Target approval, image publication, deployment and public multiuser startup remain pending.

## Reviewing T17.3

Both `run.py` commands above include the [write pause, restore and rollback rehearsal](cold_checkpoint.py). With no arguments, inspect `offline.T17.3.model`. The [SIM-01 model](cold_model.md) starts with 12 indexed copies and retains 11 after expiry. The base backup leaves a 60-second gap. Preserving the one later copy and its attempt reduces the simulated RPO to zero. The 720-second RTO and 960-second write pause also use a simulated clock.

With `--candidate` and `--gated`, also inspect `loopback.T17.3.lab`. The local processes use a separate seven-copy checkpoint.

| Fields | What to verify |
| --- | --- |
| `inventory`, `checkpoint` | The SQLite mock blocks task creation and claims. Verify that no attempts are in flight before stopping the service. A and B have each read one message. |
| `backup`, `controls` | The [cold backup](cold_vault.md) keeps key material separate. Reject all five damaged copies before startup. |
| `recovery`, `rollback` | Restore three independent copies from the same archive. Use one for the later delivery, restart the recovered service on the second and verify rollback on the third. With seven copies and a global limit of eight, both recovery targets must reject the entire two-copy delivery with SMTP `451`. |
| `delta`, `measurement` | Reconcile the [later delivery](cold_delta.md) with its single `unknown` attempt. Review local elapsed times separately from the simulation. |

**One copy is still missing from the user's mailbox.** The lab preserves it offline without importing it or automatically resending it. Ingress stays closed pending review.

## Reviewing T17.4

**First check a single run.** With no arguments, `run.py` adds `offline.T17.4` automatically. Public CI covers only this offline layer. Passing the pinned `--candidate` and `--gated` pair also adds `loopback.T17.4` to the same JSON.

- `sources` binds ten preceding tasks and `records` binds seven simulated role records. Check the environment, run, configuration and inventory together.
- `identity` compares [identity sources and historical ownership](qa_identity.md). `delivery` reconciles [notifications, writeback and receipts](qa_delivery.md). F13 lacks sufficient evidence and stays isolated and blocked separately.
- `recovery` checks [programs and recovery checkpoints](qa_recovery.md). The T17.3 delta was preserved offline during the exercise. It remains unimported, so the user is still missing one message. `blocked_controls` identifies rejected cases and `target_rechecks` lists checks that still require a deployment.

**Then combine both platforms offline.** Before running the [packet check](qa_packet.py), set these variables to the corresponding file paths.

| Variable | Input |
| --- | --- |
| `MANIFEST25`, `REPORT26` | Archived originals `OwlMail-Batch25-Manifest.json` and `OwlMail-Batch26.json`. Keep the original bytes of both files, including whitespace. |
| `DARWIN_JSON` | Complete stdout from this batch’s macOS ARM64 `run.py` with the pinned pair and `--browser`. |
| `LINUX_JSON` | Complete stdout from this batch’s Linux ARM64 `volume.py --sim-01` with its pinned pair on a temporary volume as `1000:1000`. |

```sh
python3 -B tests/multiuser/rehearsal/qa_packet.py --manifest "$MANIFEST25" --previous "$REPORT26" --darwin "$DARWIN_JSON" --linux "$LINUX_JSON"
```

Use only complete output from successful runs. Missing, mismatched or inconsistent evidence invalidates the packet. Repeat the affected task. `simulation=consistent` applies only to the mock evidence. `SIM-QA` is a simulated role, with `human_review=false` and `target=not_signed`. This step cannot approve a candidate, pilot, release, deployment or service resumption.

## Reviewing T17.5

**The written mock decision keeps the gate closed.** After T17.4, `run.py` produces `offline.T17.5` and, with the pinned pair, `loopback.T17.5`. Check `written.choice=keep_closed` in the [maintainer record](maintainer.py). T02, T16 and T17 still lack human signoff. `written.authorization_records` tracks the candidate, pilot, release and deployment separately. Each entry is `not_granted` with an empty scope and no human signatures.

- `handoff` [reconstructs the current T17.4 review](decision_input.md). F13 remains isolated. The post-backup delta is still unimported and the user is missing one message. No automatic resend or service resumption is permitted.
- `hypothetical_paths` compares [three decision paths](decision_paths.md). `keep_closed` starts nothing. `limited_pilot` models login before delivery for two participants and stops at A01. `public_open` also requires pilot completion, distribution and artifact checks, and a separate deployment scope. Recheck two participants, then one group, then the approved scope. `SIM-Maintainer` and `SIM-Deploy` are simulated roles only.
- `stop` lists [stop and retest conditions](decision_stop.md). Changes in identity, delivery, artifacts or storage require the affected checks again. During an incident, stop expansion and preserve evidence first. Retests still require independent review and a new decision.

**Combine this batch’s records.** `qa_packet.py` still accepts the original T17.4 reports and verifies T17.5 when present. For the [decision packet](decision_packet.py), reuse `MANIFEST25` and `REPORT26` from the previous section. Set `PACKET27` to the path of `OwlMail-Batch27-Packet.json` and `REPORT27` to the path of `OwlMail-Batch27.json`. Preserve the original bytes of all four archives. Generate this batch’s `DARWIN_JSON` and `LINUX_JSON` with T17.5 under the platform conditions above. Use `--browser` on macOS and `volume.py --sim-01` on Linux.

```sh
python3 -B tests/multiuser/rehearsal/decision_packet.py --manifest "$MANIFEST25" --previous "$REPORT26" --packet "$PACKET27" --report "$REPORT27" --darwin "$DARWIN_JSON" --linux "$LINUX_JSON"
```

If the packet check fails, repeat the affected tasks and collect fresh evidence. Success demonstrates only a consistent mock decision. Follow `written.target_rechecks` on the actual deployment. A01 and A02 each need separate explicit approval.
