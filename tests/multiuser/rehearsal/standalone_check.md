# T17.2 · Standalone upgrade and independent rollback

[简体中文](standalone_check.zh-CN.md) · [Joint rehearsal](README.md) · [Standalone harness](standalone_check.py)

Run from the repository root as a non-root user on an isolated macOS ARM64 host. Prepare the P04 program as in the [SIM-01 rehearsal](README.md) and separately verify the official v0.16.0 `owlmail-darwin-arm64` executable. Set `RELEASE` to the official program and `CANDIDATE` to the P04 review program. The harness pins both digests and verifies private copies before launching them. The P02 control program does not qualify as the old release.

```sh
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p 'test_standalone_check.py'
python3 -B tests/multiuser/rehearsal/standalone_check.py \
  --release "$RELEASE" --candidate "$CANDIDATE"
```

The first command runs offline unit tests only. The second runs the local upgrade and rollback with Python 3.9+ and its standard library. No existing mailbox, user credentials, identity service or deployment URL is required.

## Two independent storage runs

The old configuration specifies loopback addresses, ephemeral ports and a relative mail directory. The SQLite run also uses a relative index path. Both applications use the same settings without identity options. Every launch checks the process, listeners, version, commit marker and readiness.

| Stage | Visible / read | Observation |
|---|---|---|
| Official release | 2 / 1 | Deliver three SIM-01 calendar messages, delete one, stop and back up |
| P04 upgrade | 2 / 1 | Open the original store and configuration, check that the deleted message stays absent |
| P04 delivery | 3 / 2 | Receive a new message without changing either existing record |
| P04 restart | 3 / 2 | Check stored messages, original sources, calendars and read state |
| Official rollback | 2 / 1 | Open only a separate working copy made from the stopped backup |
| Rollback write | 3 / 1 | Receive another message and verify the upgraded store and backup remain untouched |

Each run submits synthetic mail over SMTP, matching WebSocket arrivals and deletion to REST IDs. It checks timestamps on dated messages, body, read state, original bytes, calendar bytes, filename and persisted sequence. Stopped-store manifests cover relative paths, permissions and file digests. Copies must be independent and free of symbolic links. The rollback starts from the backup point. Mail added during the upgrade stays in the upgraded directory.

## Full compatibility and Agent run

Prepare [MailDev 3.0.1](../../compat/maildev/README.md), the corresponding Node.js runtime, a race-capable Go toolchain and cached Go dependencies. Set `MAILDEV` to the trusted installed package, e.g. `tests/compat/maildev/node_modules/maildev`.

```sh
python3 -B tests/multiuser/rehearsal/standalone_check.py \
  --release "$RELEASE" --candidate "$CANDIDATE" --maildev "$MAILDEV" --mcp
```

- `--maildev` uses the frozen P04 version and commit marker in memory and excludes only the supplemental `facade_controls` observations added for 0.17.0. It replays all 16 routes, disabled controls, both rules, native relay and delayed DATA checks. All relay attempts end at a local discard observer. Existing differences are counted separately. Any new difference stops the check.
- `--mcp` runs the [Go SDK examples](../../../examples/testing/mcp/README.md) with the race detector. They exercise read-only HTTP and stdio, optional actions, restart and relay conflicts. The candidate remains a regular build. The test needs cached Go dependencies and rejects skipped checks.
- Omitted options appear as `null`. Reports include synthetic references, program and configuration digests, counts and outcomes. This verifies local standalone behavior on macOS ARM64. Target volumes, production deltas and live rollback still need separate testing. This command cannot sign off or publish a release.
