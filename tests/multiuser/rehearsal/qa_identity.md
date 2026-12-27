# T17.4 · Identity and historical ownership review

[中文](qa_identity.zh-CN.md) · [Joint rehearsal](README.md) · [Review code](qa_identity.py)

`SIM-QA` is a simulated role. This review covers two SIM-Orchard / SIM-01 participants using `explicit-history`. The actual directory, proxy, channel control and human signoff remain unverified. `verified-email` is an offline comparison only.

1. Rebuild the [T02.3 review](review_decision.py) from direct observations. Check the archived digest for both replayed and supplied references. Keep both participants, the identity owner, the proxy owner and the reviewer distinct. Check directory, namespace, domain, configuration and validity.
2. Compare all seven historical copies. B receives new mail on A’s former route at revision 4. A keeps the earlier mail. Each person sees two copies and three remain isolated. Match the T16.1 receipt to the original route. Recompute ownership for eight T16.2 notifications and two controls using current routes, login phase and deletions. The calendar refers to the offline identity digest. The outer loopback record also refers to the current platform’s review.
3. Check the T16.4, T17.2 and T17.3 identity references. Compare only the seven common labels among eleven surviving offline copies. In loopback runs also check personal counts and cross-mailbox refusals after recovery and independent rollback, then check the delta recipient against the current route. Disagreement stops the review. No signature is issued.

Run the [offline tests](test_qa_identity.py) at the repository root.

```sh
python3 -BO -m unittest discover -s tests/multiuser/rehearsal -p test_qa_identity.py
```
