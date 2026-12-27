# T17.5 · Stop conditions and rechecks for SIM-01

[简体中文](decision_stop.zh-CN.md) · [Joint rehearsal](README.md) · [Stop model](decision_stop.py) · [Tests](test_decision_stop.py)

The exercise starts and ends with the public gate closed. The model returns proposed actions only. It does not pause services, send mail or issue permissions.

## Determine the scope

The model reconstructs the closed decision from the [historical SIM-01 rules](../preflight/release_review.py) and checks its canonical JSON digest. It also checks the [T16.4 duty record](delivery_roles.py) against its pinned digest. These identify the baseline and the operator roles. They provide no new signatures.

For a planned change, pass the trigger names together to `route`. The four rows in `changes` group the 24 [existing triggers](scope_review.py) with six deployment changes. Each new trigger inherits an existing review scope.

| Area | Additional changes and corresponding scopes | Immediate response |
| --- | --- | --- |
| Identity | Domain → scope | Pause new bindings and compare prior ownership before retesting T02 and affected T16 and T17 paths. |
| Delivery | Scheduler → queue, writeback → ledger, delivery target → routing | Pause new work and claims. Check outstanding attempts, writeback and receipt evidence. |
| Candidate | Configuration → build flags | Stop promotion. Retain the earlier manifest and pin a new one before rerunning affected end-to-end checks. |
| Storage | Target scale → volume | Hold writes, restore separately and measure again with the intended capacity and permissions. |

The `mixed` example combines a namespace change, writeback change, new binary, different scale and unexpected egress. The incident takes priority. All four areas remain in scope, including the extra mailbox ownership check for a namespace change. The `return_to` list ends with independent review and a fresh decision.

## Handle incidents

The six historical conditions cover ownership drift, unresolved delivery, external delivery, artifact or configuration drift, inconsistent recovery and missed recovery objectives. Eight T16.4 alert labels map to these conditions. An alert halts expansion, closes affected ingress, pauses production, task claims and writes, and preserves the scene, ledger and deltas.

`SIM-Duty` coordinates the stop, `SIM-Messaging` pauses work and `SIM-Operations` checks receipts. An unknown submission cannot trigger an automatic resend. A standalone rollback may use the original standalone data only. The model blocks attempts to open a multiuser store with the old program. Rechecking may return a case for independent review. It never resumes service, expands access or publishes a release.

Run from the repository root.

```sh
python3 -BO -m unittest discover -s tests/multiuser/rehearsal -p 'test_decision_stop.py'
```
