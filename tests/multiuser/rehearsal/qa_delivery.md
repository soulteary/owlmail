# T17.4 · Delivery and recovery evidence

[简体中文](qa_delivery.zh-CN.md) · [Joint rehearsal](README.md) · [Checks](qa_delivery.py) · [Tests](test_qa_delivery.py)

The SIM-Orchard reviewer `SIM-QA` checks three separate sets of records. Never add their copy counts to estimate the size of one mailbox.

| Records | Required agreement |
| --- | --- |
| First delivery and backup | One accepted attempt, one personal copy and revision 2 after writeback. The queue, worker, SMTP destination, calendar and [cold recovery](cold_checkpoint.py) agree. The local recovery and rollback snapshots both retain the original writeback. |
| Business and fault scenarios | Eight notifications reconcile to their tasks, leases and receipts. The 12 main fault cases have 14 attempts and seven stored copies. F06 and F07 have receipt evidence. F08 has explicit simulated rejection evidence. All three retain their original unknown result. An empty store alone cannot prove rejection. F13 has no independent evidence and remains isolated, with no decision records. |
| Later branch | The [delta](cold_delta.md) is one independent delivery. The local check reconstructs its attempt from the queue, worker, recipient, route revision and original message. SIM-Operations reconciles it and SIM-Storage holds the evidence during the run. The user's mailbox still lacks one copy. No automatic resend or import was authorized. |

The check also rebuilds the [delivery review](delivery_decision.py), including the three simulated roles and the future-only withdrawal. Matching outer digests cannot substitute for that check. The historical model and local program observations remain separate. None of these records contains a human signature or grants permission to reopen delivery.

Run the offline tests from the repository root.

```sh
python3 -BO -m unittest discover -s tests/multiuser/rehearsal -p 'test_qa_delivery.py'
```
