# Two-user checks against the candidate CLI

[中文](Candidate-CLI.zh-CN.md) · [Identity scenarios](README.md) · [Notification scenarios](Notifications.md) · [P05 restricted checks](Acceptance.md)

The instructions below describe the dual-policy experiment. For P04, use an immutable image reference and add `--explicit-only`. Only the `explicit-history` service starts. The second service is an offline refusal control.

Use the [CLI runner](u3.py) only with a separately reviewed local candidate
image containing the normal `/app/owlmail` executable. Supply its reviewed
binary SHA-256 from the build record. A release that rejects multiuser
startup fails the check. The runner never modifies the executable or
applies a runtime gate override.

The runner resolves the image tag once for the checksum and both suites.
Before each start it verifies the tag. After startup it checks the image ID
of each running container, including restarts during address rotation. Timing
excludes the image build and teardown. The runner reports a pass only after
cleanup succeeds.

## Run

From the repository root, run the [offline tests](test_u3.py) with
`python3 -B tests/multiuser/test_u3.py`. They simulate the container engine
to check image identity, restarts, timing and cleanup without starting Docker.

Prepare the clean checkouts and dependencies in the
[notification guide](Notifications.md). The host must have a native
Linux arm64 or amd64 container engine with Compose. Allocate the
private test subnet `172.31.86.0/24` exclusively for this run.

```sh
python3 -B tests/multiuser/u3.py \
  --stargate "$scratch/stargate" --gorge "$scratch/gorge" \
  --image "${CANDIDATE_IMAGE:?}" --sha256 "${CANDIDATE_BINARY_SHA256:?}"
```

Use `--phorge PATH` for a local pinned checkout. By default the runner
executes U2 then U1 in separate projects. Use `--suite u2` or `--suite u1`
for a single matrix. Source and image preparation require network access.
The running [Compose lab](compose.cli.yaml) uses only internal networks
and private volumes with no published host ports. The image must provide
`wget` and `sha256sum`. Do not share the generated environment, SQL files,
browser state, delivery logs, credentials or mail.

## Checked outcomes

- Each policy runs its own non-root process, control database and message
  directory. The browser uses real Stargate login and the original
  [notification](notifications.cjs) and [identity](identity.cjs) assertions.
- U2 requires the Phorge worker receipts, the real Gorge mailer, individual
  mailboxes, attachment checks, rejected delivery controls and an explicit
  unknown-outcome test. After a potentially partial submission, reconcile
  the receiver before starting another lab.
- U1 sends authenticated mail over implicit TLS before and after login.
  During address rotation, both processes stop, the runner backs up both
  stores, and the offline `recipient-route` command inspects, plans and
  confirms each operation at the recorded revision. Browser assertions
  repeat after full process restarts.
- Both matrices require clean process exits. A [networkless check](inspect_offline.py)
  opens the stopped stores read-only, matches EML and metadata IDs, checks
  personal and retained owners and compares calendar attachments against
  the worker digests. It never creates an extra API route.

These checks target a specific isolated build. The production release gate
and separate operational acceptance criteria still apply.

## First candidate on 2026-12-26

Both policy containers ran `/app/owlmail` as UID/GID 10001 on Linux arm64.
The test used the standard image build for the isolated local candidate
`ece5386144219ec830010556bd7d6689ba22c3bb`. Its image ID was
`sha256:1181461b699ae80326a0a79c12bfda199b2dea6a0e6e5bfc98b9228985c22622`.
The executable inside that image had SHA-256
`3d787bfd1c9f8c673adebf9a3eb3ee66403c2e33a860e43ef46514be73108323`.
The run reused local builds of the pinned upstream services. The durations
below cover the individual project tests through offline verification and
exclude image builds and teardown.

**U2 passed in 374 seconds.** The four batches produced 12 Calendar events,
16 sent notifications and 16 ICS attachments. Both policies passed the
browser checks, including the [personal scope and cleanup assertions](Notifications.md).
The controls returned HTTP 200 for a joint delivery, 422 for the wrong
domain and 502 for both certificate mismatch and an unavailable server.
The independent acknowledgment-loss control returned 502 with one DATA
submission. Both processes exited cleanly. Each store retained eight messages
after personal deletions. The explicit-history store had two separate pending
mailboxes, while verified-email had none.

**U1 passed in 126 seconds.** Two separate users signed in before and
after address rotation. Both policies passed the missing-subject,
missing-verification, historical visibility, conflict and cross-user read
checks. The candidate CLI blocked two routes per policy offline and
reassigned one address per policy to B. Old browser sessions required a new
login after directory refresh. Full process restarts preserved the original
owners, and only future mail followed the reassigned route. Both processes
exited cleanly. The read-only audit found seven messages per policy with
three pending mailboxes for explicit-history and none for verified-email.

**Scope of the first run.** Both matrices used the first candidate image above.
The browser exercised login and direct personal API requests. Interruption of
the mailbox page's identity recheck was outside these matrices. The results
do not cover that UI failure path or the later R2 candidate.

## Candidate after the page fix on 2026-12-26

For the second run, the host Go toolchain compiled the Linux executable
from local commit `f56d500dda54ff2c0dbd9010dc37cebe90d44d0f`. The image
reused license files for the same dependencies and the original Dockerfile's
runtime stage.
The runner verified the SHA-256 of `/app/owlmail`
against the image ID before the test. It then checked that both running
containers used that image after each start and restart.

| Artifact | Reviewed value |
|---|---|
| Image ID | `sha256:55a4a7236ccee83ea8c4bd46cabb0b56db17b150416fb2fbf4c888c631fdac82` |
| Executable SHA-256 | `f08a0ab5857a447ca80b13ad6f88529acf4fc3156d4ebf0a70a58f76b3d79485` |

- **U2 passed in 574.7s.** All 12 Calendar events and 16 notification jobs
  completed. The two policies reproduced the same browser and ICS results
  as the first run. Shared delivery returned 200. The domain, TLS and outage
  controls returned 422, 502 and 502. The acknowledgment-loss case
  returned 502 and again recorded a single DATA
  submission and an unknown outcome. After cleanup by A, each store held
  eight messages. Only explicit-history retained two pending mailboxes.
- **U1 passed in 902.9s.** The runner repeated the missing-identity and
  verification checks, sign-in, session invalidation, offline address
  changes and full process restarts. Each store held seven messages.
  The read-only audit found three retained mailboxes under explicit-history
  and none under verified-email.

The timings exclude builds and teardown. Both projects were removed before
the runner reported success. These matrices exercise upstream login and
the personal API. The [browser suite](browser/README.md) separately covers
an interrupted mailbox identity recheck with controlled identity changes.
