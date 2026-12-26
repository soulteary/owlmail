# Personal inbox candidate review

[简体中文](../zh-CN/Multiuser-Candidate.md) · [Release checklist](Multiuser-Release-Readiness.md) · [Artifact record](../../tests/multiuser/review.json) · [Offline inventory and mock](../../tests/multiuser/preflight/README.md)

**2026-12-26 decision — keep the public startup gate closed.** The shipping configuration defaults to `standalone`. The ordinary binary rejects a valid multiuser configuration before it creates the control database. The review candidate runs only in a disposable lab. No runtime switch or synthetic identity provider has been added to the application.

## What was reviewed

The baseline is the third development batch on `e0e64f9248b73895e259f1071c60ef87045ebf49`. Each round froze both the gated control and the lab candidate in local Git snapshots. Their IDs are local evidence and do not identify public releases.

| Snapshot | Commit | Role |
|---|---|---|
| Initial control | `928a7c89b72cdb98887478ed1d3c926b8dbe5033` | Default behavior, refusal, migration and release comparison |
| Initial candidate | `ece5386144219ec830010556bd7d6689ba22c3bb` | Review-only CLI with all declarative checks intact |
| Updated control | `33c74a5ed6c16d6259ad7a669e02ea6f3063329e` | Standalone and startup refusal after the UI fix |
| Updated candidate | `f56d500dda54ff2c0dbd9010dc37cebe90d44d0f` | Account changes, interrupted requests and recovery after the UI fix |

Within each pair only `internal/config/mode.go` differed. The proposal lets valid multiuser configuration reach the existing ingress and personal API setup. It leaves capability checks, SMTP account validation and proxy identity handling intact. No test build tags were used for the application. Go 1.27.5 built the Darwin and Linux arm64 artifacts with CGO disabled and release linker metadata. Both initial images used the full project Dockerfile. The updated builds reused the Go build cache. The runtime stage of the same Dockerfile packaged those Linux binaries with the license bundle for the unchanged dependencies. The image ID and the SHA-256 of the executable inside the image identify different objects. Record both and recheck the affected cases whenever either changes.

## Previous inbox visible after an interrupted check

In the initial build, switching from A to B with a message open left A’s list and detail visible 1.5 seconds after a failed foreground settings request or a failed personal mailbox check during manual or automatic refresh. The stale content came from the open page. Cross-user API read checks passed.

The updated page hides the inbox when backgrounded. Only the latest foreground check can reveal it, even with polling disabled. A failed check clears the list, detail, source cache, filters and selection, invalidates outstanding reads and offers a retry. A preview failure alone preserves the selection after verification of the same user. Identity, preview and detail requests have a 10-second deadline. Polling starts at 15 seconds plus 0–1.5 seconds of jitter. Consecutive failures raise the base delay to 30, 60, 120 and then 240 seconds. A complete successful refresh resets it.

## Candidate checks

| Check | Evidence and scope |
|---|---|
| [Local processes](../../tests/multiuser/candidate/README.md) | The gated build refused startup. The candidate rejected 24 invalid configurations. It served 26 paths and 28 operations from the personal OpenAPI contract. Eleven unsupported entries returned 404. |
| [Private Linux volume](../../tests/multiuser/volume.py) | The same process checks ran as UID 1000 on a fresh named volume with no external network. They covered per-inbox and global count and byte limits, atomic recipient admission, selective pending expiry, release of capacity and a deferred merge. |
| [Browser](../../tests/multiuser/browser/README.md) | The real CLI served both modes. Standalone refreshed through WebSocket. Personal polling paused in the background, resumed on return, backed off after a failed request and cleared old mail after an identity change or 401. The harness supplied synthetic identities and tested five interrupted account changes, visibility during verification and a separate preview retry for the same user. |
| [Upstream replay](../../tests/multiuser/Candidate-CLI.md) | Separate containers use the reviewed image and the real Stargate login and Phorge notification flows with disposable users. The original [U1](../../tests/multiuser/README.md) and [U2](../../tests/multiuser/Notifications.md) component runs remain separately identified. |

Both rounds completed U1 and U2. The updated candidate took 902.9 seconds for identity and 574.7 seconds for notifications. Read-only audits after shutdown confirmed matching message counts and historical ownership across rounds.

Container tests also checked TLS continuity, POSIX ACLs, default ACLs and user extended attributes. The ordinary tar control lost access information. These checks used local Linux named volumes and separate test fixtures. The target deployment still needs its own storage drill.

For the volume check, supply the two native Linux binaries from the same review on a dedicated engine. The runner creates a temporary helper image, volume and isolated network namespace. The image build needs network access. Only the test container creates credentials, after the network has been disabled.

```sh
python3 -B tests/multiuser/volume.py \
  --candidate /review/bin/owlmail-linux-arm64 \
  --gated /review/bin/owlmail-closed-linux-arm64
```

## Recovery and rollback

1. Stop access and delivery. Stop writers and preserve the current state, including messages newer than the backup. Track any uncertain submissions for reconciliation.
2. Freeze the control database, mail, metadata, attachments, journal state, configuration, SMTP accounts and matching TLS material together. Protect keys separately. Verify file sizes, hashes, modes and ownership before restoring to a new, empty location.
3. Point the copied configuration at the new paths. Verify personal ownership, retained history, raw bytes, attachment digests, read state, quotas and pending work. Reopen again to check idempotence. Losing the control database must prevent startup over existing mail. A derived search index cannot reconstruct authority.
4. On failure, preserve the failed copy and recover from a verified backup into another empty location. Keep multiuser service closed if there is no previously accepted multiuser deployment. Standalone rollback uses its own original data. Never open a multiuser directory in standalone mode.

## Conditions still open

- **T02** requires actual mailbox ownership, immutable subject identifiers, address reuse rules and proxy trust evidence in the target deployment. Choose `explicit-history` when continuous ownership is uncertain.
- **T16** requires the target scheduler, delivery ledger and operator reconciliation of uncertain mail. The lab runs the original SQL workers in stages. A shared verification sink cannot prove two real users independently control their addresses.
- **T17** requires a restore on the intended storage, verification of the exact intended release artifacts, and a separate decision on the startup change. Review the existing gate assertions, API descriptions, documentation and rollback evidence together. A passing lab run does not authorize a release.

Individual inboxes are the scope. Shared spaces, multiuser MCP, WebSocket, MailDev and MailCatcher compatibility, S3, outbound Relay and webhooks stay outside it. See [Stargate deployment](Stargate-Deployment.md) and [configuration](Configuration-Reference.md).
