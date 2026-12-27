# T17.3 · SIM-01 recovery points and missing copies

[简体中文](cold_model.zh-CN.md) · [Joint rehearsal](README.md) · [Original model](../preflight/restore_mock.py) · [Loopback backup](cold_vault.md)

**One copy still needs import.** The mock exercise preserves one new message and its single delivery attempt offline. The outcome stays `unknown`, with zero automatic resends. Ingress stays closed and service never resumes for users.

Run the offline checks from the repository root. They use the bundled SIM-01 inventory and disposable local storage. No listener, candidate binary or external data is required.

```sh
python3 -B -O -m unittest discover -s tests/multiuser/rehearsal -p 'test_cold_model.py'
```

## Replay the reviewed model

[`rehearse`](cold_model.py) reruns the original file and SQLite exercise. It compares the logical result with `tasks["T17.3"]` from the original SIM-01 release review. The comparison removes only `backup.bytes`, `backup.archive_sha256` and `backup.manifest_sha256` because local SQLite files may differ. Each run checks its own archive and file inventory. `model_sha256` covers the remaining sorted JSON before redaction. The report replaces addresses with route labels and omits paths.

1. Pause production and claims, inventory attempts, close ingress, join maintenance, close writers and verify exclusive access. The initial inventory has zero writers, in-flight attempts and unknown outcomes. The later attempt belongs to a separate branch.
2. Restore 26 files into a fresh location. Process the receipt journal, load mail, clean pending records, check the merge journal and run first maintenance. `SIM-Deleted` was already staged outside the 12 indexed copies. Removing `SIM-Expired` leaves 11. Neither returns on restart or independent rollback.
3. Four personal copies and two copies of one shared message give A and B three visible copies each. A has read `SIM-Shared-A` and B has read `SIM-Copy-B-01`. Their limits are 3 and 4 with 0 and 1 free. Three historical copies stay isolated, one waits and one merge remains deferred at A’s limit. `SIM-Route-A` now routes to B at revision 4, `SIM-Route-A2` to A at 2 and `SIM-Route-B` stays blocked at 3. Historical ownership stays unchanged.
4. Reject missing control data, a missing key source, changed permissions, modified calendar bytes and a mixed checkpoint. Check the recovered state on another restart and on an independent rollback copy. No previous binary is approved.

The loopback backup starts from the original **seven** mail copies. The 12-to-11 cleanup and shared-message cases above belong to the offline model.

## Read the clocks separately

| Evidence | Simulated seconds from pause | Missing message copies |
| --- | --- | --- |
| Base checkpoint only | Checkpoint at 120, incident at 180, gap 60 | `missing.base_only = 1` |
| Base plus verified offline capture | Capture at 180, simulated RPO 0 | `missing.after_preservation = 0` |
| Restored mailbox | No import and no reopening | `missing.user_visible = 1` |

Isolated acceptance at second 900 gives a simulated RTO of 720 seconds. The modeled write pause lasts 960 seconds within a scripted 1,800-second window. `timing_measured=false` applies to all these numbers.

For the loopback run, `measure` uses 14 local `monotonic_ns` readings after the caller reconciles the one-copy supplement. `timing_ms.intervals` gives the elapsed milliseconds since the previous event, keyed by the ending event. Raw clock samples stay private.

| Events in order | Observations |
| --- | --- |
| `pause → inventory → stopped` | Creation and claims paused, attempts counted, ingress closed and process exited |
| `checkpoint → backup → captured → incident` | Consistency verified, cold backup completed, branch delta preserved, isolated recovery declared |
| `restore → doctor → first_start → restart → accepted` | Fresh restore, offline diagnosis, two verified starts and shutdowns, isolated acceptance |
| `rollback → end` | Independent rollback verified, final reconciliation completed with ingress closed |

`base_only_gap` and `preserved_gap` run from `checkpoint` and `captured` respectively to `incident`. A positive interval after capture can coexist with zero missing preserved copies. `rto` runs from `incident` to `accepted`. `freeze` measures only `pause` through `end`, including rollback. These local intervals establish neither user downtime nor compliance with a deployment recovery objective.
