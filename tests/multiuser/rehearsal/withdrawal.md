# T16.4 · Pause, inventory and switch future work

[简体中文](withdrawal.zh-CN.md) · [Joint rehearsal](README.md) · [Fault ledger](fault_ledger.md) · [On-call review](delivery_roles.md) · [Original withdrawal model](../preflight/delivery_review.py)

Run from the repository root. The second command selects just the withdrawal tests.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_withdrawal.py
```

Compare `offline.T16.4.drill` with `loopback.T16.4.drill` when running the local pair. Both replay the same four T16.3 cases in disposable SQLite databases. Each timeline has its own simulated clock. The four checkpoints do not describe a simultaneous production snapshot.

| Case | Checkpoint | Pending writeback | Native action after resuming |
|---|---|---|---|
| F05 | `prepared`, second 0 | No | The standby worker submits once at second 15 using the original ID. |
| F06 | `submitting`, second 0 | No | A new lease cannot repeat the submission. At second 120 isolate as `unknown`. A separate review confirms receipt. |
| F07 | `unknown`, second 0 | Yes | Write back the original state and record confirmed receipt separately. No resend. |
| F10 | `accepted`, second 2 | Yes | Complete writeback only. |

`checkpoints` includes the worker, lease, revisions, attempts and copies at the cut. Two items need writeback. Only F10 is already accepted. The four native ledgers contain three attempts and three simulated copies at the pause, four of each after draining. These counts replay a subset of T16.3 and add no new SMTP traffic.

## What to check

1. `pause` rejects new work, claims and submissions. Refusal counts refer to distinct native tasks. Close and reopen the routing and native databases, compare committed rows and confirm the pause still holds.
2. `resume` routes only `SIM-Future-Legacy` to `legacy`. The future ID represents an assignment only. A native worker cannot claim it. All four prior IDs reject a legacy claim. Five duplicate wakeups leave the owner map unchanged.
3. `withdrawal` must match the original inventory, immutable snapshot digests, final states, dispositions and owner map. Compare each full timeline with T16.3, including rejected attempts and old projection updates. No writeback remains pending.
4. `control` opens F13 in a fresh directory after the main databases are gone. Missing evidence keeps it blocked across a restart. The producer cannot switch or assign a future ID in this separate exercise.

The gate models one scheduler in a fixed sequence. It does not measure multi-process coordination, run an upstream consumer, switch a live route or approve fallback. A target exercise needs an authorized legacy path, actual pause and restart evidence, independent receipt reconciliation and [review by all three roles](delivery_roles.md).
