# U3 local process checks

[简体中文](README.zh-CN.md) · [Upstream identity lab](../README.md) · [Release criteria](../../../docs/en/Multiuser-Release-Readiness.md) · [P02 build instructions](build-pair.md) · [P05 restricted checks](../Acceptance.md) · [Joint SIM-01 rehearsal](../rehearsal/README.md)

The example below uses the original dual-policy lab. Add `--explicit-only` for P04. This checks all 24 refusals and the extra policy refusal. Old mail must stay isolated with no automatic merge journal across recovery.

Use two executables from the same review cycle. The candidate runs only in a disposable lab. The ordinary gated executable must reject the same valid multiuser configuration before creating an authority database. This runner does not build the binaries or modify any runtime gate.

The HTTP client supplies **synthetic proxy assertions** for generated users on `127.0.0.1/32`. Any local process could use that same peer address, so use a private host or an isolated container. The test exercises HTTP, STARTTLS, SMTP AUTH, the mailbox and the control database. Actual Stargate authentication, Phorge notifications, deployment storage and approval to enable multiuser mode require separate evidence.

## Run

Use Python 3.9+ with its standard SQLite, TLS and SMTP modules, OpenSSL supporting `req -addext` and Apache `htpasswd` supporting bcrypt. Run as the intended non-root service user from a matching repository checkout. The test reads the checked-in [system account example](../../../examples/multiuser/accounts.yaml.example) and the [JSON](../../../openapi/multiuser.json) and [YAML](../../../openapi/multiuser.yaml) contracts.

```sh
python3 -B tests/multiuser/candidate/verify.py \
  --candidate /review/bin/owlmail-candidate \
  --gated /review/bin/owlmail-gated
```

To select a filesystem, set `TMPDIR` or pass `--scratch` with an existing writable directory. Only a newly allocated private child is used. The two executables must be different. The runner checks their SHA-256 digests before and after the run. Retain the summary together with the build provenance and filesystem information. Any failed check exits nonzero. Mail, credentials and application logs stay out of the summary.

The runner creates short-lived SMTP credentials, a local certificate and disposable SQLite databases. It uses OS-selected loopback ports, ignores inherited OwlMail and provider settings, and sends only to synthetic `example.test` recipients. Test directories are removed on normal completion and handled failures. If the runner is forcibly stopped, stop the associated lab process before cleaning up its private data.

## What passes

| Area | Required evidence |
|---|---|
| Startup | The gated build refuses multiuser mode. The candidate refuses 24 invalid configurations with the expected diagnostics, including incorrect identity, TLS, account, domain and path settings, incompatible features and invalid policy limits. |
| HTTP | The dedicated OpenAPI JSON and YAML match the repository. The runner performs every documented method and path successfully, checks the personal mailbox scope, verifies 11 disabled operations return 404 and checks that missing identity returns 401. The Go registration test `TestMultiuserContractCoversExactRegisteredWhitelist` separately compares the entire route table. |
| Quotas | SMTP rejects the whole multi-recipient transaction if one mailbox is full. Per-mailbox and aggregate message and byte limits reject excess mail without evicting another user's data. A decoded attachment contributes to usage. Deleting a message restores capacity. |
| Recovery | A full target defers a verified historical merge. After a clean stop, the runner copies the entire installation, including configuration, TLS material, account hashes, mail, attachments, metadata, SQLite control state and its pending merge journal. It checks the file manifest and modes before opening a second copy under a new absolute path. |
| Restored service | Original IDs, ownership boundaries, read state, raw bytes, attachment content and capacity survive. Deletion lets the deferred merge finish. Another process restart retains the completed merge. A third copy without its control database must fail without recreating the authority or altering mail. The original and backup manifests remain unchanged. |
| Pending retention | With the process stopped, a clock fixture ages only generated sidecar receipt times and the pending mailbox creation time. Startup cleanup removes expired pending data and preserves a fresh message with an old MIME Date and an equally old personal message. A second sweep retires the empty mailbox, records the audit and frees its pending slot. |

The clock fixture accelerates retention. It does not measure a full day of wall-clock time. This is a clean-stop restore on one selected filesystem. Run the separate crash, storage portability and production backup drills before drawing conclusions about those environments.

## Local observation on 2026-12-26

The non-root macOS 26.5.1 arm64 run on APFS passed all rows above, including all 28 documented operations. Both binaries reported `vcs.modified=false`. The revisions below are local frozen review snapshots. The working tree's public gate remains closed.

| Build | Revision | Executable SHA-256 |
|---|---|---|
| Isolated candidate | `ece5386144219ec830010556bd7d6689ba22c3bb` | `b86942a24ab3c1b673b274e7ec9b7cd6cf132b68e75512f77c78cc9ab589e310` |
| Gated | `928a7c89b72cdb98887478ed1d3c926b8dbe5033` | `a38be7686781dac91da62a24fdae3a30a7b2872fdbeac05d09b8456a01d17db3` |
