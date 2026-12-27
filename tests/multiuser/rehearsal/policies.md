# T02.2 · SIM-01 history under two claim policies

[简体中文](policies.zh-CN.md) · [Joint rehearsal](README.md) · [Identity checks](identity.md)

Run from the repository root with Python 3.9+. Both commands use the local fixture only.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_policy_matrix.py
```

Read `offline.T02.2.policies` in the JSON. Each cell lists **visible to A / visible to B / pending / isolated**. The `visible` lists identify each user's copies. The `owners` map distinguishes the owner or state of each delivered message.

| Stage | explicit-history | verified-email (offline comparison only) |
|---|---|---|
| `before_login` | 0 / 0 / 2 / 0 | 0 / 0 / 2 / 0 |
| `unverified` | 0 / 0 / 2 / 0 | 0 / 0 / 2 / 0 |
| `verified` | 0 / 0 / 0 / 2 | 1 / 1 / 0 / 0 |
| `new_mail_restart` | 1 / 1 / 0 / 2 | 2 / 2 / 0 / 0 |
| `blocked` | 1 / 1 / 1 / 2 | 2 / 2 / 1 / 0 |
| `rotated` | 1 / 1 / 0 / 3 | 3 / 2 / 0 / 0 |
| `reassigned` | 1 / 1 / 0 / 3 | 3 / 2 / 0 / 0 |
| `reassigned_restart` | 2 / 2 / 0 / 3 | 4 / 3 / 0 / 0 |

## Check each copy

- The primary policy, `explicit-history`, keeps all three historical messages isolated. The comparison policy, `verified-email`, assumes three synthetic proofs of continuous control covering the pending periods for A's and B's original addresses and A's new address. A sees two additional messages and B sees one. B has no proof covering A's earlier use of the reassigned address.
- Each entry in `copies` contains the SHA-256 of the original body, a route label and ownership just before reassignment (`before`), just after (`after`) and after final restart (`reopened`). Future messages are marked `not_delivered`. A's first new copy and B's second use the same route. Each stays with its own recipient.
- The `audit` records two blocks at revision 3 after the first backup. Following the second backup, A's original address changes to revision 4 for B's future mail. B's original address remains blocked. Both policies must agree on all four new messages and route changes.

The [checker](policy_matrix.py) replays the [original histories](../preflight/history.py) and checks the [existing review baseline](../preflight/signoff.py), body digests and owners. It omits addresses, audit IDs, confirmations and proof references. P04 allows only `explicit-history` and must refuse startup with `verified-email`. The rehearsal grants no target sign-off, pilot or release approval.
