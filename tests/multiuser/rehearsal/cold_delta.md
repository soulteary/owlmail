# T17.3 · Reconciling a delivery after the SIM-01 checkpoint

[简体中文](cold_delta.zh-CN.md) · [Joint rehearsal](README.md) · [Address reassignment](routes.md) · [Original recovery model](../preflight/restore_mock.py)

**The recovered users are still missing one message.** The separate evidence set accounts for that message and its single delivery attempt. Both serving copies stay at the seven-message checkpoint. Ingress remains closed.

## Run from the repository root

Run the [offline tests](test_cold_delta.py) with disposable SQLite files and a simulated sender and receiver. For the second command, set `CANDIDATE` and `GATED` to the absolute paths of the [pinned local pair](../candidate/README.md). Only this command submits mail to the loopback process.

```sh
python3 -B -O tests/multiuser/rehearsal/test_cold_delta.py
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

## What gets preserved

1. [The capture](cold_delta.py) opens an independent restore of the stopped backup. SIM-A now uses route A2. Route A belongs to SIM-B at revision 4. Route B remains blocked. Only this branch receives `SIM-Delta-B`.
2. An exclusive intent record identifies the simulated queue, worker and single attempt. The harness submits one message and one calendar over authenticated implicit TLS. The local receiver accepts the message. The simulation then withholds the final acknowledgment from the upstream ledger, which records `unknown` with retry disabled. This models a lost reply at the ledger boundary without interrupting TCP.
3. SIM-B can read the original bytes and attachment. SIM-A gets HTTP 404 for the raw message. Existing personal IDs and read flags must match. After shutdown the check compares the envelope, mailbox, route revision, EML, attachment bytes and metadata. The seven previous copies and upstream checkpoint must stay intact.
4. A private directory (`0700`) holds six read-only files (`0400`) for the intent, outcome, routing snapshot, EML, calendar and sidecar. Only after rereading the set and checking its contents does the local monotonic clock mark capture. The harness checks both stopped recovery targets against the earlier checkpoint. A changed file, a second attempt or an imported copy fails reconciliation.

## Reading the result

In the JSON report, inspect `loopback` → `T17.3` → `lab` → `delta`. `reconciled=true` means that the receiver evidence and the original `unknown` attempt are accounted for. `automatic_resends=0` and `imported=false` apply to both recovery targets. Each lacks one message and one attempt from the supplement (`missing_copies=1`, `missing_attempts=1`). The offline set preserves both, so `unrecoverable_copies=0` while `user_available=false`.

`SIM-Storage` holds the supplement for the rehearsal. `SIM-Operations` must review the receiver proof, ownership and delivery history before any import or reopening decision. No resend is approved. The runner removes the temporary files at exit. It reports synthetic references, counts and digests only. This exercise makes no claim about target backup media, production queues, restart authorization or service availability.
