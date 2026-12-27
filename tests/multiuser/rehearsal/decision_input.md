# T17.5 · Handoff from independent review to a simulated decision

[简体中文](decision_input.zh-CN.md) · [Combined rehearsal](README.md) · [Handoff code](decision_input.py)

The handoff accepts only the existing SIM-Orchard / SIM-01 scenario. `review_batch=27` identifies the T17.4 review format and historical baseline. Batch 28 reconstructs that review from the ten prerequisites of the current run. The handoff carries `review_sha256` and `evidence_sha256` and grants no authority.

1. Project the inputs through T17.4, omitting any earlier T17.5 output without modifying the originals. Check the pinned offline review and rerun the [cross-stage checks](cross_review.py) on this run’s identity, delivery and recovery evidence. A newly computed outer checksum cannot substitute for matching observations.
2. Offline evidence has no program or platform. Loopback evidence must also match the local programs, configuration and checkpoint. Only the total size of the generated files may vary in the delivery supplement across platforms. It must be a positive integer. Checksums cannot attest to execution time, provenance or human approval.
3. Pass on the two synthetic subjects, the `explicit-history` scope, seven record references, the mock reviewer and required rechecks. F13 remains isolated with no conclusive receiver evidence. The separate post-backup delivery has receiver evidence but is still missing from the user’s mailbox. Neither permits an automatic resend. Import and service resumption remain unauthorized.

The handoff retains `target=not_signed` and `public_gate=keep_closed`. Each individual report still needs the separate [two-platform review](qa_packet.py). A failed handoff requires a recheck of the affected stage.

Run the [offline tests](test_decision_input.py) from the repository root.

```sh
python3 -BO -m unittest discover -s tests/multiuser/rehearsal -p test_decision_input.py
```
