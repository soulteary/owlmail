# Multiuser preparation and offline simulation

[简体中文](README.zh-CN.md) · [T02.0 identity](identity.md) · [T16.0 delivery](delivery.md) · [T17.0 recovery](release.md) · [Joint SIM-01 rehearsal](../rehearsal/README.md)

**Start with the fictional SIM-Orchard environment.** From the OwlMail repository root, run the following with the Python 3.9+ standard library. No network, services, containers, accounts or existing mail are required.

```sh
python3 -B tests/multiuser/preflight/demo.py
```

The [demo](demo.py) reads only [SIM-01](mock.json) and takes no arguments. The [in-memory model](orchard.py) follows two participants, a calendar notification and a recovery. A successful run reports `inventory.status` as `mock_consistent` and lists nine rejected variations under `blocked_controls`.

| Scenario | Inspect | Expected outcome |
|---|---|---|
| A moves and B takes over A's former address | `simulation.identity.stages` and `owners` | With `explicit-history`, A / B see 0 / 0 after verification, 1 / 1 after new mail, then 2 / 2 after reassignment and more mail. Three messages remain isolated. A keeps A's earlier copy |
| A invites B. Delivery succeeds before writeback stops | `simulation.delivery` | Track only B's `SIM-Copy-B-01`. Writeback clears the pending flag at revision 2, with one attempt and state `accepted` |
| Recover and restart | `simulation.recovery` | Seven messages, one tracked delivery and exactly one corresponding copy. Ownership and digests match. `timing_measured` is `false` |
| Change one assumption per run | `blocked_controls` | Reject shared verification, recycled IDs, legacy-only delivery, manual consumption, absent ledger, split databases, external fallback, publishing builds and recovery over the source |

The model serializes state in memory and checks its digest. Deployment tests must still establish login, proxy behavior, address conflict responses, scheduling, leases, SMTP, ICS and storage performance. Mock artifact hashes come from test strings. RPO 0 seconds and RTO 900 seconds are fictional objectives. CI uses only fixtures and sample inputs.

## Batch 17 inventory

From a complete source tree, run the following with Python 3.9+, SQLite and POSIX permissions. The first command checks identity and delivery. The second joins all five preparation tasks and replays recovery in disposable directories. Both use the fixed SIM-01 data.

```sh
python3 -B tests/multiuser/preflight/inventory_mock.py
python3 -B tests/multiuser/preflight/batch17.py
```

| `tasks` | How to read the result |
|---|---|
| P01 | The [historical rehearsal and restricted target index](evidence.md) have separate checks. All three historical decisions remain `not_signed` |
| P02 | Expect `not_supplied` unless you follow the [pair build guide](../candidate/build-pair.md) and pass `--pair`. Verification reads four local executables without running them |
| T02.0 | The [identity inventory](identity.md) assigns two copies each to A and B. Three stay isolated. Separate verification channels are a simulation assumption |
| T16.0 | The [delivery inventory](delivery.md) distinguishes the `legacy` U2 lab, simulated `native` delivery and the unknown target mode. N01–N04 apply only to confirmed gaps |
| T17.0 | The [storage plan](release.md) records simulated downtime, recovery objectives, checkpoints and rollback. Historical text fixtures and local P02 files stay separate. No target release candidate is frozen |

Success means the mock checks completed. Public startup stays gated. The report carries no target credentials, authorization or human signatures.

## Joint rehearsal for T02.1, T16.1 and T17.1

Use Python 3.9+ with `sqlite3` on Linux or macOS and a temporary directory supporting POSIX permissions. The [rehearsal](rehearse.py) uses only the original SIM-01 fixture and temporary data. A changed inventory, extra argument or failed reconciliation causes a nonzero exit without a partial success report.

```sh
python3 -B tests/multiuser/preflight/rehearse.py
```

| Entry under `tasks` | What to check |
|---|---|
| [T02.1 identity](identity.md) | 32 synthetic cases cover the proxy, current address verification, expiry, address changes and conflicts. `verified_routes` captures both routes at invitation time |
| [T16.1 delivery](delivery.md) | A background thread consumes a temporary SQLite task. Verify a single attempt for `SIM-Copy-B-01` with revision 2 written back. Compare the body and ICS bytes at source and receipt |
| [T17.1 recovery](release.md) | Reconcile the actual mock receipt with the seven-message model. Restore seven bodies, one ICS and one control record into a new directory. Create a separate rollback copy. `reconciled` reports state and attachment hashes and the recipient |

The demo writes temporary files and uses a simulated clock. It measures no production recovery times and contacts no identity, scheduler or SMTP service. Both `target_tested` and `release_approved` remain `false`. [Python tests](test_rehearse.py) verify that conflicting routes, receipts, archives or attachments stop the exercise.

From a full checkout, run the [Go comparison](../../../internal/api/orchard_rehearsal_test.go) with the repository toolchain and race detection support. It reads a fresh rehearsal report, compares ten personal API responses in process, and checks ownership, retained history, recipient visibility and control store failure. It never starts a listener. CI runs both suites alongside the independent U0 configuration check.

```sh
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardRehearsal$' ./internal/api
```

## T02.2 Mail history and address reuse

Replay the same seven messages in two independent temporary stores. A keeps earlier mail when B takes over A's address. With the original `explicit-history` setting, A and B each see two messages and three remain isolated. The `verified-email` comparison adds fictional evidence of continuous ownership, so A ends with four messages and B with three.

The first command produces the [eight-stage ownership report](history.md). The second checks it against Go storage and the personal API in a full checkout. Neither needs external services.

```sh
python3 -B tests/multiuser/preflight/history.py
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardHistory$' ./internal/api
```

## T02.3 Identity scope and sign-off rehearsal

The [sign-off rehearsal](signoff.md) rebuilds the identity matrix and reassignment evidence, checks separate simulated records for A and B and the proxy configuration, then rejects nine invalid variations. The exercise covers two subjects and three sample addresses in `SIM-Team` under `explicit-history`. Verify that `decision.target` is `not_signed` and `scope.approved_policies` is empty. No person has signed and no deployment is authorized.

```sh
python3 -B tests/multiuser/preflight/signoff.py
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardSignoff$' ./internal/api
```

## T16.2 through T17.5 delivery, withdrawal and recovery

The third command reruns the joint exercise. Use the first two to inspect intermediate results. The last command needs Go and project dependencies. Run from the repository root.

```sh
python3 -B tests/multiuser/preflight/dispatch.py
python3 -B tests/multiuser/preflight/delivery_review.py
python3 -B tests/multiuser/preflight/release_review.py
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardNotifications$' ./internal/api
```

- **T16.2** starts two fresh stores after reassignment. Each policy gets three calendar events, four notifications and four ICS files before first login and the same after. First login shows 0/0 for `explicit-history` and 2/2 for the comparison policy `verified-email`. Add a separate To/Cc control, then let A read and delete their shared copy and clear their control. Final counts are 1/3 and 3/5, with four extra isolated copies under the first policy. Python checks MIME, ICS, ZIP and read-only reopen. Go exercises visibility and independent copies through personal APIs using temporary stores.
- **T16.3–4** replay twelve SQLite fault timelines. The simulated lease, backoff, stale submission and observation windows are 15, 30, 120 and 180 seconds. Two of three `unknown` outcomes have a copy and one has confirmed non-receipt. Preserve all three states. Any new delivery needs separate approval and a linked new ID. An extra unresolved control must stay isolated and block approval. Pause production before switching future mail to `legacy`. The original native consumer and ledger retain four in-flight items.
- **T17.2–3** verify two text fixtures without building products. Restore 26 files after stopping mock writers. Compare seven original owners, route revisions and the delivery checkpoint across a restart and separate rollback copy. The base snapshot leaves a 60-second gap. Preserving and reconciling one extra message and attempt offline gives a simulated RPO of 0 seconds and RTO of 720 seconds. The delta stays offline. No target storage was measured.
- **T17.4–5** use the [pinned v0.16.0 references](sim-01.v0.16.0.json) to replay the historical decision `keep_public_gate_closed`. Separate tests check today's source and public gate. The rehearsal has no target inputs, scheduler connections, signatures, pilot approvals or releases.

## Record a target environment

1. Make a private copy of the [empty template](target.example.json) outside the repository. Keep `kind=target`, all keys and the nesting. Record one environment, run, platform and distribution format per inventory. Leave unknown values as `null`. Keep simulated materials out of deployment evidence.
2. Under `common`, identify the environment, run, configuration revision, independent reviewer and intended OwlMail instance. Use case-sensitive `*_ref` codes for resources, roles and restricted records. Use 2–64 ASCII letters, digits, hyphens or underscores, starting with a letter. Reserve `SIM-` for simulations. Reuse the same code for the same resource. Owners retain underlying evidence according to the three guides above. Omit names, actual addresses, connection strings, headers, credentials and mail.
3. Use the table below. For booleans, `true` indicates owner confirmation. Record a known gap as `false`. The checker tests consistency and cannot verify the evidence behind references.
4. Pass the path of the private copy to the [checker](check.py). The first command below deliberately uses the blank form and should exit with code 1. The second runs offline regressions.

```sh
python3 -B tests/multiuser/preflight/check.py tests/multiuser/preflight/target.example.json
python3 -B -m unittest discover -s tests/multiuser/preflight
```

| Task | Rules |
|---|---|
| T02.0 | A and B need independent identities and verification channels, separate from the inbox being claimed. Select `explicit-history` or `verified-email`. The latter requires `history_continuity_ref`. Both require current control |
| T16.0 | Record the effective `legacy` or `native` mode. A legacy-only inventory reports `native_gap` and needs a separate estimate for integration. All three database codes must match. Match T02.0's domain and allow one implicit TLS backend pointing to `common.inbox_ref` |
| T17.0 | Use `os/arch` for `platform` and `binary` or `oci` for `format`. Supply separate candidate and gated executable SHA-256 values as 64 lowercase hex digits. OCI also requires both platform manifest hashes. Keep index details under `manifest_ref`. Leave platform manifest hashes empty for binaries |
| T17.0 recovery | Use nonnegative integers for `runtime_uid`, `runtime_gid` and RPO, and a positive integer for RTO. Measure objectives in seconds. Record UTC freeze times such as `2027-01-10T02:00:00Z`. Use a short storage type code. Identify the mail root, external control database, backup medium, isolated restore destination and rollback copy separately. Operators must verify physical isolation |

Exit `0` means either a consistent simulation or a target inventory awaiting human review (`needs_human_review`). Exit `1` reports gaps under `missing` and `blocked`. Exit `2` signals an unreadable file, invalid structure or invalid fields. Check `invalid` or compare against the template. Diagnostics omit input values. Each workstream needs human review before dependent work begins. The [prior decision](../review.json) and [public startup gate](../../../internal/config/mode.go) remain unchanged.
