# T17.1 · Cold restore of SIM-01

[简体中文](recovery.zh-CN.md) · [Local CLI prerequisites](../candidate/README.md) · [Release and storage boundaries](../preflight/release.md)

Run the [joint rehearsal](run.py) from the repository root. The first command replays the fixed offline model. The second exercises recovery checks with disposable files and stand-ins for the process and doctor.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -O tests/multiuser/rehearsal/test_recovery.py
```

To include the local process, set `CANDIDATE` and `GATED` to the absolute paths of the private P04 candidate and P02 gated build for this host. Only the runner creates the installation. It accepts no existing mail directory, backup or deployment input.

```sh
python3 -B tests/multiuser/rehearsal/run.py --candidate "$CANDIDATE" --gated "$GATED"
```

## What the process run checks

1. The upstream worker has returned and the CLI has stopped cleanly. Reject a surviving listener record or SQLite WAL, SHM or rollback journal. Do not attempt a database repair. Check both databases, the settled delivery, seven EML files with matching metadata and one decoded calendar.
2. Inventory every directory and regular file, including hidden state, the control database outside the mail directory, local configuration, synthetic SMTP and TLS material and the upstream ledger. Reject links and special files. Keep the names, modes, local UID/GID, file sizes and SHA-256 values in memory. Seal a temporary ZIP with mode `0400` and record its digest separately.
3. Verify the archive and restore to a new directory using the original inventory. Compare the complete manifest before starting the CLI. Run offline `doctor` and check that the manifest stays identical. Start the restored copy twice, stopping cleanly each time. Restore the same archive into a separate rollback directory, repeat diagnosis and start that copy once. On each start, authenticate to SMTPS and issue NOOP without sending mail. Each observation must match the pre-stop reference. After each stop the harness also checks all seven EML files, including the three hidden copies, the configuration and the upstream ledger against their original fingerprints.
4. Five additional copies test missing control data, missing TLS key, changed permissions, altered calendar bytes and an inconsistent ledger revision. Each must fail manifest verification before startup. The upstream checker must also reject the revision independently. Recheck the original installation, the archive and the first restored tree after rollback. The harness removes its private copies and archive at exit.

## Read the JSON

- `offline.T17.1` retains the scripted clock from the original SIM-01 fixture. Its RPO of 0 seconds and RTO of 600 seconds are simulated.
- `loopback.T17.1` includes the snapshot, inventory totals, calendar digest, five rejected controls, read-only diagnosis and restart and rollback results. `timing_ms` measures local phases with a monotonic clock. Restore includes archive and manifest checks. Each start includes observation and shutdown. These measurements exclude the original shutdown, upstream pause and service reopening.
- The temporary directories share a local filesystem. The exercise makes no claim about target storage, ACLs, remote media, deployment keys, crash recovery, full downtime, RPO or RTO. The public gate stays closed. Keep the executable pair, archive, private file inventory and credentials out of published artifacts.
