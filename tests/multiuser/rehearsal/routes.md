# T02.2 · Stop writes, block routes and change future delivery

[简体中文](routes.zh-CN.md) · [Run the rehearsal](README.md) · [Policy comparison](policies.md) · [Route operations](../../../docs/en/Recipient-Route-Operations.md)

From the repository root, run the offline tests with temporary SQLite fixtures and a stand-in for the command. To include the CLI, use the two pinned programs in the [joint rehearsal guide](README.md). The exercise creates a new SIM-01 installation.

```sh
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_route_audit.py
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

Read `loopback.T02.2.audit` in the JSON output. P04 runs with `explicit-history`. The worker finishes and the lab process exits cleanly before each maintenance window. Check for leftover listener records, listener locks and SQLite journals. Copy the entire stopped installation and verify paths, modes and file digests. Keep both backups separate from the source until the exercise ends.

| Checkpoint | Messages | Operation | Revision | Previous and resulting holder |
|---|---:|---|---|---|
| `SIM-Backup-1` | 4 | Block A's original address | 2 → 3 | A → A, delivery stopped |
| `SIM-Backup-1` | 4 | Block B's original address | 2 → 3 | B → B, delivery stopped |
| `SIM-Backup-2` | 5 | Route future deliveries at A's old address to B | 3 → 4 | A → B, delivery resumes |

Both original holders encounter conflicts if they present the old claims while blocked. A verifies a new address and binds A2 at revision 2. B's simulated proof of control over A's old address still leaves that route blocked until the second stop, backup and confirmed reassignment. B's old address remains `blocked`. Both personal mailboxes retain their original owners.

- `checkpoints` records both pre-change states. The first has zero operator records and the second has two. Recheck both backup manifests with each verification.
- `transitions` joins inspection, read-only plan, explicit offline confirmation, execution receipt and durable `binding_audit` evidence. Check the target subject, source and target mailboxes, route ID, revision, reason, plan digest and audit ID. Actual identifiers and confirmation values stay in the lab. Only the control database file may change on each apply.
- `controls` requires specific CLI refusals for reassignment before a block, a missing offline declaration, confirmation from a different plan and reuse of an obsolete revision.
- `operator_records` counts only the three operator actions. Check successful login and conflict evidence separately. Re-read personal ownership, routes and audit entries after restart and rollback. Repeated claims do not inflate the operator count.

The experiment uses synthetic proofs and operator actions. Actual address control, maintenance windows, backup custody, operators and reviewers require separate target evidence.
