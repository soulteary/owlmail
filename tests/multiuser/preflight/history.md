# T02.2 Mail history and address reuse

[简体中文](history.zh-CN.md) · [Preparation](README.md) · [T02.1 identity](identity.md) · [U1 scenario](../README.md)

**Reassignment changes future delivery only.** Compare two messages sent to `a@orchard.test`. A received `SIM-Copy-A-01` before the change and still owns it after restart under either policy. B receives `SIM-Copy-B-02` after the change under both policies. B's former address `b@orchard.test` stays blocked. A now uses `a2@orchard.test`.

## Run and read the comparison

Run these commands from the repository root. The first needs the Python 3.9+ standard library with SQLite. The second needs the repository's Go toolchain and race detection support. Both clean up their temporary directories on exit.

```sh
python3 -B tests/multiuser/preflight/history.py
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardHistory$' ./internal/api
```

The [replay](history.py) reads the fixed [SIM-01 inventory](mock.json) and reuses the two verified routes from T02.1. Each policy receives the same seven messages in separate stores. A failed check or inventory mismatch exits 1. Extra arguments exit 2. Neither case prints a partial report. On success, inspect `stages` under each entry in `policies`. Each cell lists **visible to A / visible to B / pending / isolated**. The last two counts sum to `retained`.

| Stage | `explicit-history` | `verified-email` |
|---|---|---|
| `before_login` One message each | 0 / 0 / 2 / 0 | 0 / 0 / 2 / 0 |
| `unverified` A opens an empty mailbox | 0 / 0 / 2 / 0 | 0 / 0 / 2 / 0 |
| `verified` Both addresses verified | 0 / 0 / 0 / 2 | 1 / 1 / 0 / 0 |
| `new_mail_restart` One more each, stores reopened | 1 / 1 / 0 / 2 | 2 / 2 / 0 / 0 |
| `blocked` Both old addresses blocked, one message at A's new address | 1 / 1 / 1 / 2 | 2 / 2 / 1 / 0 |
| `rotated` A verifies the new address, B still sees a conflict | 1 / 1 / 0 / 3 | 3 / 2 / 0 / 0 |
| `reassigned` Offline change before any new mail | 1 / 1 / 0 / 3 | 3 / 2 / 0 / 0 |
| `reassigned_restart` One more each, stores reopened | 2 / 2 / 0 / 3 | 4 / 3 / 0 / 0 |

The inventory selects `explicit-history`. It keeps `SIM-Past-A`, `SIM-Past-B` and `SIM-Past-A2` outside personal mailboxes. The `verified-email` comparison adds fictional proof for each pending period. The [history model](history_mock.py) requires a matching subject, address and proof reference, with coverage from the first pending delivery through verification. Both `received` and `continuity` use simulated time. A merges twice into an existing mailbox. B arrives verified and claims the original pending mailbox directly. Later control of A's former address gives B no claim to A's mail.

## Check the evidence

1. Inspect the two offline copies in `backups`. The replay closes both databases, copies them together, compares the bytes and reopens the copy. The logical `state_sha256` covers the policy, receipt times, message digests, ownership, routes and audit records. Mock confirmations are specific to one checkpoint.
2. The [route model](recycle_mock.py) blocks both old addresses at revision 3, up from 2. Both reject mail and both original holders get `conflict` on another binding attempt. After rotation one old contact resolves to another subject and the other disappears. Old verification cannot carry over. Fresh verification by B still leaves the block in place.
3. After the second stop, only A's original address advances from 3 to 4. Check route IDs, subjects, revisions and backup references for the two `block` events and one `reassign` in `audit`. An earlier recipient snapshot is invalid. Compare `owners` at `rotated` and `reassigned`. Every existing ID should have the same owner. Check the final recipient, owner and body SHA-256 in `messages`.
4. The [Go comparison](../../../internal/api/orchard_history_test.go) independently exercises OwlMail's mail directory, control store and offline route operations. It compares stored mail and personal views at all eight stages, then checks 28 in-process API responses across two people, seven messages and two policies. The owner receives 200 and all other reads return 404.

Continuous ownership checks and binding confirmations to backup digests belong to this simulation. Go uses trusted verification flags and its own route plan confirmation. Mock values cannot authorize operator commands. Real directory refresh, browser session expiry, SMTP, backups and human review still require [U1](../README.md) and the [offline route guide](../../../docs/en/Recipient-Route-Operations.md). Current verification alone cannot establish historical control. Keep `explicit-history` if continuity is unknown. This exercise grants no deployment approval.
