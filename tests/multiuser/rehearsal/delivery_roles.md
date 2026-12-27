# T16.4 · Delivery review and on-call duties

[简体中文](delivery_roles.zh-CN.md) · [Joint rehearsal](README.md) · [Unknown outcomes](fault_review.md) · [Original withdrawal model](../preflight/delivery_review.py)

Run from the repository root. The first command runs SIM-Orchard / SIM-01 offline. The second runs only the [role tests](test_delivery_roles.py).

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_delivery_roles.py
```

Read `offline.T16.4.roles` and, when running the local pair, `loopback.T16.4.roles`. Within each run, three synthetic records share the run evidence digest `evidence_sha256`, original withdrawal model digest `reference_sha256` and duty plan digest `duty_sha256`. The current scope covers only `explicit-history`. The historical two-policy business totals include a comparison run and do not represent current traffic.

| Synthetic role | Review |
|---|---|
| Business owner `SIM-Business` | Never resend F06 or F07. Any replacement for F08 would need separate approval and a new ID linked to the original. No resend has approval. |
| Mail operations `SIM-Operations` | Record the three independent receipt findings. Keep F05, F06, F07 and F10 under native ownership. Only future work may follow the legacy path. |
| Independent reviewer `SIM-QA` | Recompute the two preceding record digests and check for unresolved main cases. F13 lacks evidence and stays isolated. It blocks its own decision and `control.records` must remain empty. |

## When to stop and review

`monitor` retains the original assignments. `SIM-Duty` coordinates the stop. `SIM-Messaging` watches the queue, leases and writeback, and pauses production and claims. Mail operations preserve the ledger and check copies. The business owner checks whether the notification is still needed. QA reviews the combined record. Stop on cross-mailbox visibility, unauthorized recipients, unexpected egress, unexplained loss, duplicates, unexpected resends, unresolved deliveries or inconsistent recovery.

Preserve the checkpoint and subsequent changes, reconcile in-flight work and copies, clear pending writeback and retest the affected paths. Under the [T02.3 rules](scope.md), changes to Phorge, Gorge, routing, queues, leases, ledgers or retry policy require T16 and the delivery recovery and reconciliation checks in T17. An independent review and a fresh business and operations decision must precede any restart. Automatic restart is disabled.

The [reviewer](delivery_roles.py) rejects 12 altered copies per run. They cover absent roles, a conflicting reviewer, reused record IDs, different evidence, missing duty coverage, automatic restart, unauthorized resend, unresolved main work, review records for F13 and claims of human confirmation. Callers must recompute the run evidence digest independently before invoking `verify`. Digests support comparison only. The script cannot sign, switch paths or restart a service. Human signatures remain empty and the public gate stays closed.
