# T16.3 · Independent reconciliation of uncertain deliveries

[简体中文](fault_review.zh-CN.md) · [Joint rehearsal](README.md) · [Original fault model](../preflight/faults_mock.py) · [Notification scheduling](../preflight/delivery.md)

Start in the repository root. The first command runs the fixed SIM-Orchard / SIM-01 offline exercise. The second runs just the [review tests](test_fault_review.py). Neither requires an account, a service or external network access.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_fault_review.py
```

Read `offline.T16.3.review`. If you ran the pinned local programs as described in the joint rehearsal, also check `loopback.T16.3.review`. The field `model_sha256` refers to the original T16.3 model. The field `evidence_sha256` covers all 13 current observations. Both use JSON with sorted keys for reproducibility. Neither grants approval.

## Main matrix and separate control

`main` counts only F01–F12. Fourteen attempts produce seven stored copies. The 12 original delivery records include five accepted, three failed, one cancelled and three unknown outcomes. `main.alerts` retains the order and repetitions of alerts per case. `main.differences` requires zero unexplained losses, duplicate copies, external deliveries, unexpected resends and unreconciled cases.

The [reviewer](fault_review.py) checks the delivery ID, attempt count, copy count, copy IDs, receiver evidence and the body and ICS byte digests for each case. Both content digests must be null when nothing was stored. Unrelated copies, changed content, missing evidence fields or changes to the original model fail the entire run.

All four cases below keep the original `unknown` ledger state and exactly one attempt. A separate disposition never triggers automatic resubmission.

| Case | Receiver evidence | Copies | Simulated disposition |
|---|---|---:|---|
| F06 Worker stops after submission | Stored | 1 | Receipt confirmed. Do not resend |
| F07 Final reply lost | Stored | 1 | Receipt confirmed. Do not resend |
| F08 Final reply lost | Explicit rejection | 0 | Nonacceptance confirmed. Any replacement requires separate approval and a new ID linked to the original |
| F13 Independent blocking control | Insufficient evidence | 0 | Keep isolated and block this decision |

`main.dispositions` contains only F06, F07 and F08. F13 appears separately under `control` with `isolated=true` and `blocked=true`. Zero copies alone cannot prove nonacceptance. `SIM-Operations` and `SIM-Business` are simulated roles. Both `human_confirmed` and `resend_approved` remain false. There is no human sign-off and the public gate stays `keep_closed`.
