# T02.3 · Independent review and scope

[简体中文](scope.zh-CN.md) · [Joint rehearsal](README.md) · [Participants](participants.md) · [Identity and proxy](authority.md) · [Original model](../preflight/signoff.md)

Run from the repository root. The first command uses only the fixed SIM-01 inventory. The second runs the independent review tests.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_scope_review.py
```

## Reading the scope

Read `offline.T02.3.scope`. If you run the pinned local executable pair as described in the joint rehearsal, also read `loopback.T02.3.scope`. Only `source` differs. Mixing offline participant records with loopback owner records fails review. Identity owner, proxy owner, A, B and reviewer `SIM-QA` must all be distinct. The reviewer checks the original inventory, archived model digest, both owner records and both participants' per-message views.

- The scope covers only `SIM-A` and `SIM-B` in `SIM-Team` and three example routes in `SIM-Domain`. Other addresses in that domain remain outside the exercise.
- `SIM-Route-A` delivers only future messages to B at revision 4. `SIM-Route-A2` belongs to A at revision 2. `SIM-Route-B` stays blocked at revision 3.
- The review covers only `explicit-history`. The `verified-email` branch is an offline comparison.
- `validity` applies only to the current `SIM-01` run and `SIM-Config1`. A different run or configuration requires a new record. `assertion_ttl_seconds=86400` is the modeled lifetime of a verification assertion. `target_expires_at=null` means no target grant exists. It cannot authorize indefinite access.
- Expect `domain_wide=false`, empty `approved_policies` and `human_signatures`, and false flags for target testing, pilot approval and release approval. The public gate stays `keep_closed`. Each deployment needs its own scope, validity period and independent reviewer.

## When to repeat checks

`retest_rules` retains the five original rules. `retest_by_change` lists the affected tasks for each of 24 known changes. The [review module](scope_review.py) provides `retest_for(changes)` for a nonempty list of change names. It combines all matches and removes duplicates in rule order. Empty or unknown inputs fail.

| Change | Repeat |
|---|---|
| Identity source, namespace, proxy, subject lifecycle, address mapping or reuse, claim policy, continuity, scope | T02 and identity-dependent T16 and T17 checks |
| Namespace | Also reconcile existing mailbox ownership |
| Phorge, Gorge, routing, queue, lease, ledger, retry policy | T16 and T17 delivery restart and reconciliation |
| Volume, backup tool, runtime identity, certificate restore | T17.3 and affected identity, TLS and delivery checks |
| Commit, build flags, binary, image digest | Pin the artifacts again, repeat affected T17 checks and run target end-to-end verification |

For example, `["namespace", "queue"]` matches the first three rows. Running only the queue checks would miss identity and existing mailbox ownership.
