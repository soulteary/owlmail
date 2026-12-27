# T17.4 · Candidate and recovery review

[简体中文](qa_recovery.zh-CN.md) · [Joint rehearsal](README.md) · [Review code](qa_recovery.py)

Run the local checks at the repository root. The tests only need the Python standard library.

```sh
python3 -B -O -m unittest discover -s tests/multiuser/rehearsal -p 'test_qa_recovery.py'
```

The review reads completed SIM-01 observations. It does not start another service or replay a delivery.

- **Historical model.** The T17.0 text pair has no executable or image. Match its references to T17.1 and T17.2. Check the recovery state, calendar, delivery reference and [simulated timeline](cold_model.md). There were 12 copies before cleanup and 11 afterwards. The 720-second interval is scripted. Offline review has no measured result or observed program.
- **Local programs.** Match the [platform pair and load sample](freeze.py) with the identity and delivery reviews and the program used for recovery. Check the local identity profile, both rejected startup controls and the non-root identity. Review the stored observations for [backup and recovery](cold_vault.md), including the seven messages, sidecars, two databases, two separately stored materials, five rejected copies, read state, quotas, two recovery starts and one independent rollback start. The review checks reported inventory and digest consistency. Private files are removed after the run.
- **Timing.** Convert the 13 elapsed intervals from milliseconds to integer nanoseconds. Recompute the gaps from checkpoint and preservation to the incident, the interval from incident to isolated acceptance and the full pause through reconciliation. That last interval includes the independent rollback. No user service was reopened.
- **Delta.** [One message and one attempt](cold_delta.md) were preserved in the lab. The attempt remains `unknown`. Zero messages are unaccounted for, but the user still lacks one. There was no import or automatic resend.

Target recovery, capacity and approvals are pending. This review grants no release or deployment authorization.
