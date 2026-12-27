# T02.3 · A and B mailbox reviews

[简体中文](participants.zh-CN.md) · [Joint rehearsal](README.md) · [Per-copy ownership](copies.md) · [Address changes](routes.md)

Run from the repository root. The first command checks the original offline model. The second uses temporary fixtures and stand-ins for local process results.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_participants.py
```

Read `offline.T02.3.participants`. Providing both pinned executables as described in the [joint rehearsal](README.md) also produces `loopback.T02.3.participants`. Each run checks both participants together and fails if either record disagrees.

| Check | SIM-A | SIM-B |
|---|---|---|
| Record | SIM-Participant-A | SIM-Participant-B |
| Verification channel | SIM-BoxA | SIM-BoxB |
| Original → current route | SIM-Route-A → SIM-Route-A2 | SIM-Route-B → SIM-Route-A |
| After verifying the new address, before operator reassignment | `bound` | `conflict` |
| Visible both before and after reassignment | SIM-Copy-A-01 | SIM-Copy-B-01 |
| Additional copy visible after delivery and restart | SIM-Copy-A-02 | SIM-Copy-B-02 |

The [fixed participant scenario](../preflight/participant_mock.py) supplies the expected labels. The current rehearsal supplies the observed ownership and visibility. Of five delivered messages on either side of reassignment, each participant can read one and cannot read four. The two future messages have yet to arrive and do not count as hidden. Each participant finally sees two and cannot read five, including all three isolated messages.

The loopback path cross-checks both personal API views and stored ownership. B cannot see A's earlier mail after receiving A's original route. A changed address or expired proof adds no access. B's first calendar notification must match the T16.1 recipient copy, body and calendar digests. Recovery must preserve the delivery record, the check for stable copy IDs and both mailbox totals. Output contains only synthetic labels and check results.

`old_login_invalidated` comes from the offline upstream model. The local process receives synthetic assertions. Independent channels, actual session expiry and personal confirmation still require target evidence. Both records retain `human_confirmed=false` and `target_tested=false`. This rehearsal cannot approve a pilot or release.
