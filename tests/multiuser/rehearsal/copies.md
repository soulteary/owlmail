# T02.2 · History of the seven SIM-01 messages

[简体中文](copies.zh-CN.md) · [Joint rehearsal](README.md) · [Policy comparison](policies.md) · [Route operations](routes.md)

Run the first command from the repository root for offline checks with disposable SQLite and MIME fixtures. The second runs the local P04 and P02 control programs prepared in the joint rehearsal guide.

```sh
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_copy_history.py
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

## Per-message checks

Read `loopback.T02.2.history.copies`. Each `revision` comes from the routing decision stored at SMTP ingress. When B takes over A's original address, `SIM-Copy-A-01` stays with A. Only the newer `SIM-Copy-B-02` follows the reassigned route. The local policy is `explicit-history`.

| Sample | Route | Ingress revision | Final owner |
|---|---|---:|---|
| SIM-Past-A | A original | 1 | Isolated |
| SIM-Past-B | B original | 1 | Isolated |
| SIM-Copy-B-01 | B original | 2 | B, with the T16.1 calendar |
| SIM-Copy-A-01 | A original | 2 | A |
| SIM-Past-A2 | A new | 1 | Isolated |
| SIM-Copy-A-02 | A new | 2 | A |
| SIM-Copy-B-02 | A original | 4 | B |

## Stages and evidence

Read the ten checks in `history.stages`. The first two cover arrival before login and initial binding. The next eight cover new mail, first restart, blocking both original addresses, mail for A's new address, verification, reassignment, future delivery and a complete restart. A `pending` route awaits its first binding. An `isolated` copy remains in its separate historical mailbox after binding. Neither should appear in a personal mailbox.

The [checker](copy_history.py) matches EML files with their metadata, SMTP envelope, ingress revision and account. It uses the control database and initial binding audit to identify historical mailboxes, and checks both directions of each personal mailbox link. It reads committed SQLite WAL changes during service and requires a checkpointed read-only database after shutdown. Restore and rollback use the same original observations.

Each message must retain its ID, raw EML digest, transaction, envelope and mailbox after first observation. Output includes only fixture labels, body and calendar digests and check results. Random IDs and raw message digests stay in memory for the current run. The result cannot approve address reuse in a deployment.
