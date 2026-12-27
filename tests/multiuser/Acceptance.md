# P05 · Multiuser candidate acceptance

[简体中文](Acceptance.zh-CN.md) · [Local CLI](candidate/README.md) · [Browser](browser/README.md) · [U3](Candidate-CLI.md)

## Public CI and SIM-01

The [public job](../../.github/workflows/integration-examples.yml) uses repository fixtures and synthetic records. Run these offline checks from the source root with Python 3.9+.

```sh
python3 -B -m unittest discover -s tests/multiuser -p 'test_u3.py'
python3 -B -m unittest discover -s tests/multiuser -p 'test_native*.py'
python3 -B -m unittest discover -s tests/multiuser/candidate
python3 -B tests/multiuser/native_delivery.py --mock
python3 -B -m unittest discover -s scripts/release
```

These commands need no candidate, engine or deployment. `mock_consistent` covers the producer, task, ledger, copy and writeback in SIM-01. Collect the [five redacted records](native_delivery.example.json) independently from their sources for an actual first delivery.

## Isolated review branch

Use a separate checkout with P04 applied and the matching OpenAPI JSON and YAML. The `--explicit-only` flag belongs to the test runners. The public control must refuse multiuser startup. The review candidate accepts only `explicit-history` and must refuse `verified-email` plus the 24 invalid configurations. The restore test checks isolated history, read flags, quotas, deletion, new delivery and the second restart. The separate dual-policy lab retains its deferred merge test.

```sh
python3 -B tests/multiuser/candidate/verify.py --candidate "$CANDIDATE" --gated "$GATED" --explicit-only
python3 -B tests/multiuser/native_probe.py --image "$IMAGE" --binary-sha256 "$IMAGE_BINARY_SHA256"
python3 -B tests/multiuser/browser/run.py --binary "$CANDIDATE" --chrome "$CHROME_BIN" --browser-dir "$BROWSER_DIR" --explicit-only
python3 -B tests/multiuser/u3.py --stargate "$STARGATE" --phorge "$PHORGE" --gorge "$GORGE" --image "$IMAGE" --sha256 "$IMAGE_BINARY_SHA256" --explicit-only
```

- The browser verifies an empty unverified view and binds both users before sending mail. Checks include real tab visibility, interrupted requests, account changes, 401 and standalone WebSocket updates.
- U3 runs U2 then U1 on an exclusive subnet with separate new projects and volumes. The [overlay](compose.explicit.yaml) puts the second backend in an offline negative-control profile. It must exit with the policy error before creating the control database. Routing, delivery, rotation and stopped-state inspection use only the first backend. Keep the original dual-policy run in its own experiment.
- U2 uses scripted legacy workers. U1 shares Mailpit. Native scheduling, independent mailbox control and deployment approval need separate evidence. Never pass existing projects, mail directories or data volumes to these labs.

## Restricted job

The [restricted workflow](../../.github/workflows/multiuser-acceptance.yml) requires manual dispatch from a protected branch in a private review mirror. Configure independent reviewers and allowed branches for the `multiuser-acceptance` environment. Use an exclusive ephemeral Linux worker labeled `owlmail-acceptance` under a non-root account. Install Go, Python 3.10+, SQLite, OpenSSL, Apache `htpasswd` with bcrypt, Node, desktop Chromium, Xvfb, Docker and Compose supporting `!override`. Install Playwright dependencies from `tests/browser/bun.lock`. Use isolated networks and read-only inputs. Building upstream dependencies may require access to package sources.

Set these environment variables. All file and checkout paths must be absolute and outside the working tree.

| Variables | Contents |
|---|---|
| `REVIEW_COMMIT` | Reviewed commit, matching the workflow SHA |
| `CLI`, `CLI_SHA256` | Same-platform downloadable executable and SHA-256. The workflow checks its Git metadata |
| `CANDIDATE`, `GATED`, `GATED_SHA256` | A copy of the program in the reviewed image, same-platform public control executable and control SHA-256 |
| `IMAGE`, `IMAGE_BINARY_SHA256` | Locally available `repository@sha256:platform-manifest-digest` and SHA-256 of the program inside. Require identical bytes in `CANDIDATE` |
| `CHROME_BIN`, `BROWSER_DIR` | Browser executable and a separate test directory with `node_modules` |
| `STARGATE`, `PHORGE`, `GORGE` | Clean [pinned](../../examples/multiuser/u0/versions.json) local checkouts |
| `INVENTORY`, `EVIDENCE` | A filled [target inventory](preflight/target.example.json) and the five redacted first-delivery records. Mock data is rejected |

The job checks the offline records, platform, program and OCI manifest. Its native probe requires `--review-commit "$REVIEW_COMMIT"` to match the OCI revision and version labels to the reviewed commit and checkout VERSION before startup. It rechecks digests after testing. When the downloadable CLI differs from the image program, run both CLI and browser checks on each. All required checks must complete. A successful run still requires human review. Never upload browser state, user data, mail, logs, expanded Compose configuration or candidate files. Reconcile uncertain delivery before further action.

## Probe and first-delivery evidence

The [native probe](native_probe.py) requires a locally available immutable image ID or repository digest. It never pulls images or attaches existing volumes. It compares the packaged executable bytes before startup and uses synthetic TLS and SMTP settings. The process runs as UID/GID 1000 and PID 1. The default check verifies the packaged command, schedule and actual automatic result. It also checks liveness, readiness and the personal API. Storage losing write access must fail readiness while preserving liveness. The test restores write access, stops the disposable container, starts it again and checks automatic scheduling.

With local Podman, run `--engine podman` first. Repeat with `--explicit-health` for a separate comparison. Keep both `probe` and `packaged_metadata` results. An explicit command cannot compensate for a missing or failing default. The CLI and browser checks exercise authentication and mail delivery separately against the same executable digest.

The [first-delivery checker](native_delivery.py) reads local, redacted records only. Pin the same inventory with [P01](preflight/evidence.md) `--inventory-sha256`. Supply five independent `source_ref` values covering the producer, consumer, ledger, receiver and projection. Use the same alias for the same object across sources. For the first delivery to participant B, independently hash the decoded body and ICS attachment bytes at the receiver. Agree on the same byte representation at the producer. Keep aliases and digests only. Exclude addresses, message content and credentials.

```sh
python3 -B tests/multiuser/native_delivery.py --inventory "$INVENTORY" --evidence "$EVIDENCE" --binary-sha256 "$IMAGE_BINARY_SHA256"
```

A single attempt and matching copy, accepted result and current projection without pending writeback are required for human review. This tool never connects to a target, submits mail, retries uncertain outcomes or grants approval.
