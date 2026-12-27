# T17.0 · Artifact and recovery preparation

[简体中文](release.zh-CN.md) · [Preflight](README.md) · [Candidate review](../../../docs/en/Multiuser-Candidate.md) · [Release criteria](../../../docs/en/Multiuser-Release-Readiness.md)

**Waiting for the target environment.** The default is `standalone`. Public multiuser startup remains closed. The records below identify local experiments from 2026-12-26. Target platforms, candidate approval, build location, storage, restore space, owners and time objectives remain unconfirmed.

## T17.0 SIM-01 build and storage boundaries

Run `python3 -B tests/multiuser/preflight/batch17.py` and inspect `tasks["T17.0"]`. No deployment volume is accessed.

| Object | Scope |
|---|---|
| `plan` and `text_fixtures` | The model specifies Linux arm64 binaries, ext4 and UID/GID 10001. Its two historical hashes identify text samples with no executable content |
| `tasks.P02` | [Build and check a local pair](../candidate/build-pair.md) to compare the [two-run reference](p02.v0.16.0.json), file sizes, hashes and Go metadata. Each of Linux and macOS has two arm64 programs. `local_files_checked` makes no runtime, OCI or target claims |
| `rehearsal` | `SIM-Mail`, `SIM-Control`, `SIM-Vault`, `SIM-Restore` and `SIM-NewCopy` are distinct. Simulated downtime permits 1,800 seconds, with RPO and RTO objectives of 0 and 900 seconds. The snapshot alone misses 60 seconds. Reconciling and retaining the delta offline gives simulated values of 0 and 720 seconds. The delta remains unimported |
| `target` | Storage and timing remain unmeasured. Record actual runtime ownership, permissions, media, isolated restore, rollback and review separately |

The exercise must stop on missing control data, missing key recovery sources, lost permissions, changed attachments or mixed checkpoints. If recovery fails, preserve new data, keep ingress closed and obtain an independent review. Never open a multiuser directory in standalone mode.

## Existing artifacts

These are 12-character prefixes from `updated` in [review.json](../review.json). Use full values for verification. Only `internal/config/mode.go` differs between snapshots. Both used Go 1.27.5, arm64, CGO disabled and no application test tags.

| Role | Commit / tree | Darwin binary SHA-256 | Linux binary SHA-256 | Local Linux image ID |
|---|---|---|---|---|
| Gated control | `33c74a5ed6c1` / `5ca14e7d3468` | `df658c32cd16` | `002a0db841bc` | `88672c6a273c` |
| Candidate | `f56d500dda54` / `f54899b71885` | `22a9de9f7a41` | `f08a0ab5857a` | `55a4a7236cce` |

The offline review checked four Git snapshots and the SHA-256 and `go version -m` output of eight executables across two rounds. Image checks used four saved records only. In `initial`, each image contained a different binary digest from the corresponding Linux file. The updated images packaged the checked files and the digests match. The [image test](../Candidate-CLI.md) expects the SHA-256 of `/app/owlmail` for `--sha256`. A local image ID cannot establish a registry digest.

## Release engineering record

The [target JSON template](target.example.json) summarizes the platforms, delivery scope and one candidate/control pair per environment. In the referenced restricted inventory, keep one row per **role × platform × format** and map the OCI index to each platform manifest and in-image executable. Use resource aliases and evidence references. Exclude credentials, keys, messages and environment dumps.

| Record | Fields to supply |
|---|---|
| Scope and approval | Environment, run, configuration revision, owner, independent reviewer, date, integration approval reference, control or candidate, OS/architecture, executable or OCI |
| Source and build | Full commit, tree, parent, diff, clean status, dependency locks and base image digests, toolchain, flags, fixed UTC timestamp, restricted builder and output location |
| Verification | Filename, bytes, SHA-256, embedded version and commit. For images add platform manifest digest, index digest where applicable, local ID after loading and in-image executable digest. Record startup and restart checks separately |

The [release workflow](../../../.github/workflows/release.yml) builds Linux and Darwin amd64/arm64 and Windows amd64 executables, plus Linux amd64/arm64 images. Confirm each supported target. The [staging workflow](../../../docs/en/Releasing.md) fixes one UTC build timestamp, retains the private archive and checks the same digest independently at acceptance and publication. The [Docker workflow](../../../.github/workflows/docker.yml) can push from main. The [Build workflow](../../../.github/workflows/build.yml) uploads snapshots on non-PR runs.

**Isolated pre-tag rehearsal.** Use an isolated builder without publication rights. Build `./cmd/owlmail` locally from clean source with locked dependencies, release flags and consistent version, commit, branch and timestamp inputs. Export a private OCI archive using the full [Dockerfile](../../../Dockerfile). Store the control and authorized candidate separately. Avoid release tags, workflow dispatches, pushes and uploads. Retain the verified bytes and repeat affected checks on drift. Freeze the final candidate after T02 and T16 sign-off. Review release approval separately.

## Storage and independent review record

The [CLI checks](../candidate/README.md) covered stopped restores on APFS and a [temporary named volume](../volume.py). Separate fixtures passed the named volume check. TLS, metadata and default ACL checks timed out through the Docker-compatible interface and passed on Podman reruns. The image defaults to UID/GID 1000:1000. The [two-policy lab](../compose.cli.yaml) used 10001:10001. Confirm actual mappings.

| Owner | Confirm before rehearsal |
|---|---|
| Storage and backup | Filesystem, volumes, runtime UID/GID and mapping, modes and applicable ACLs, extended attributes and labels. Identify source, backup tool and medium, read-only recovery point, empty isolated target and rollback copy separately. Check capacity, exclusive writers and isolation from live delivery |
| Application and notifications | Capture one recovery point for the entire mail directory including hidden state, attachments, metadata and journals, the external control database with remaining WAL/SHM/journal files, indexes, configuration, identity and proxy settings, system accounts and TLS recovery sources. Record upstream queue and ledger checkpoints, in-flight and uncertain attempts |
| Data owner and on-call team | Assign freeze and recovery leads. Set UTC freeze start and end, maximum pause, RPO and RTO in seconds. Define the incident reference time. Compare the gap to the latest consistent recoverable point and count lost items. Measure recovery from declaration through isolated acceptance and track the write pause separately |

Rehearse the [recovery procedure](../../../docs/zh-CN/Multiuser-Recovery.md). Pause scheduling, close ingress and confirm all writers have stopped. Verify the manifest, digests and permissions before restoring into a fresh location and redirecting paths. Run offline `doctor`, then verify A/B ownership, routes, raw messages, attachments, read state, quotas, pending work and changes since backup. Restart again to check idempotence. A separate copy missing its control database must refuse to take over existing mail. Keep disposable lab scripts away from existing volumes.

**Stop conditions.** Require confirmed isolation, authorization and a freeze window before starting. On artifact drift, manifest or permission mismatches, cross-user exposure, unintended delivery, unresolved changes or missed targets, keep ingress closed and preserve the scene. Make a fresh copy from the immutable backup and reconcile before resuming. Keep multiuser service off if no verified prior version exists. Standalone uses its own original data only. Record measurements, differences, actions, evidence and reviewer sign-off date.

## T17.1 · SIM-Orchard / SIM-01 offline rehearsal

Run `python3 -B tests/multiuser/preflight/rehearse.py` from the repository root. The [rehearsal](recovery_mock.py) accepts only the [fixed mock inventory](mock.json), writes real files in a private temporary directory and cleans up automatically. `SIM-Builder`, `linux/arm64`, ext4 and UID/GID 10001:10001 are simulated settings. The rehearsal never builds or starts OwlMail, publishes artifacts or accesses target storage.

The mock scope covers binary delivery only, with no OCI image. Two non-executable ASCII files without trailing newlines represent the artifacts. The program checks mode `0400` and both digests after writing and before cleanup.

- Candidate `SIM-candidate` → `ca7690ada313d55f62a7993c27619b6d9629b26456f9ce81d10f1785acdc6e34`
- Gated control `SIM-gated` → `f2cc726bf480b603b43f72d1dee56451bf3605e4fb8fc6620ea01c449421c067`

1. Close all writers. `SIM-Mail` holds seven message bodies and B's ICS attachment. `SIM-Control` holds one JSON record for ownership, routes, the ledger and writeback. Check the file set, sizes, SHA-256 and modes (`0700` directories and `0600` files). Save the read-only archive `SIM-Vault`.
2. Restore only to a fresh `SIM-Restore` directory. Block an existing target or any overlap with the source. Reload from disk twice to simulate restart. A and B each retain two messages, with three still isolated. `SIM-Queue` queues tasks. The simulated ledger in `SIM-Meta` tracks only the [calendar notification](delivery.md) `SIM-Delivery-01`. Verify one `SIM-Copy-B-01` with matching owner, ID and content. The reread attachment supplies `backup.ics_sha256` with the original CRLF bytes intact.
3. Restore a separate rollback copy `SIM-NewCopy` from the same archive. Verify state and unchanged source and archive. [Negative tests](test_recovery_mock.py) cover artifact drift, changes during the freeze, missing control state, permission and attachment changes, manifest mismatch, restoring over source and missed deadlines.

**Simulated clock.** `SIM-Duty` pauses writes within the 2027-01-10 02:00–02:30 UTC window. Writes stop at 02:00. The checkpoint and simulated incident occur at 02:02. Restore checks finish at 02:12 and rollback checks at 02:14. RPO is 0 seconds, RTO is 600 seconds (target 900), and the write pause is 840 seconds (window 1,800). With `timing_measured=false`, these figures do not measure storage performance. Real builds, process restarts, isolated volumes and production backup media still need verification.
