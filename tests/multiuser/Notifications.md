# U2 calendar notifications for two personal inboxes

[简体中文](Notifications.zh-CN.md) · [Identity and claims](README.md) · [Phorge events](phorge/README.md) · [Release checklist](../../docs/en/Multiuser-Release-Readiness.md)

This lab creates calendar events in Phorge and follows their notifications through the database, queued workers, Gorge and implicit TLS SMTP to two users signing in through Stargate. OwlMail runs in a tagged Go component test. Normal release binaries continue to reject multiuser startup.

## Reproduce

Use the [U1 prerequisites](README.md) plus tar. Reserve `172.31.86.0/24` on a dedicated Linux arm64 or amd64 container engine. Run U1 and U2 sequentially because they use the same subnet. Building requires network access. From the OwlMail repository run the following commands.

```sh
scratch=$(mktemp -d)
git clone --depth 1 --branch v1.8.5 https://github.com/soulteary/stargate.git "$scratch/stargate"
git init -q "$scratch/gorge"
git -C "$scratch/gorge" fetch --depth 1 https://github.com/soulteary/gorge.git e9ca3b7af2cc8914207fc22ffb499f5069d3364c
git -C "$scratch/gorge" checkout -q --detach FETCH_HEAD
python3 -B tests/multiuser/u2.py --stargate "$scratch/stargate" --gorge "$scratch/gorge"
```

The [runner](u2.py) fetches [pinned Phorge](../../examples/multiuser/u0/versions.json) by default. Supply `--phorge` to reuse a clean checkout at that revision, as in this run. It verifies sources, builds Gorge and the Phorge image and creates a fresh project. All runtime networks are internal. No host mounts or published ports are required. Each policy has a separate data directory and control database. Herald sends login challenges to the lab Mailpit. Calendar messages use a single SMTP target in Gorge. The runner removes its containers, volumes, local project images and temporary configuration. Never share rendered Compose data, mail, credentials, codes or browser state.

## Redacted observations on 2026-12-26

macOS arm64, Podman 5.8.3, Compose 5.1.4, Go 1.27.5. Phorge revision `e2eab00eb21ee9ff04b66b27ea835673f3e6027b`. The mailer and file service were built from Gorge `e9ca3b7af2cc8914207fc22ffb499f5069d3364c` with `vcs.modified=false`.

The native editor creates three events per batch with visibility restricted to A, B and both, respectively. The test checks each viewer's access and archived worker results. Private events generate one message each. The joint event generates one per participant. Four batches produced 12 events, 12 successful publication tasks, 16 successful mail tasks and 16 ICS files. Each batch drained before the SMTP target switched. A separate control with To and Cc created two copies per policy for the same `run_id`.

| Phase | explicit-history, A / B | verified-email, A / B |
|---|---|---|
| Before login | Two pending each | Two pending each |
| Visible after first verification | 0 / 0, history retained | 2 / 2, direct claim |
| After new mail, including the control | 3 / 3 | 5 / 5 |
| A marks the joint event read | 1 / 0 read | 1 / 0 read |
| A deletes the joint copy and cleans its run | 1 / 3 plus four retained messages | 3 / 5 |
| Final stored copies including pending | 8 | 8 |

- [Browser checks](notifications.cjs) use separate sessions. They verify the envelope, event marker, text, HTML, raw source, ICS name and digest. Each ZIP member must match the corresponding personal raw message. Mixed-owner batches return 404 without changing either mailbox. Foreign and absent IDs return identical status and body for detail, source, HTML, attachment, inspection, export and mutation requests.
- Another user's cursor returns 400. Waiting for a shared run returns only the caller's copy. Waiting for the other envelope recipient times out. B retains its content, attachment and unread state after A's cleanup. The [storage check](../../cmd/owlmail/multiuser_u2_test.go) also verifies the ingest account, matched recipients, personal and pending owners, and the four retained ICS files that neither user can see.

## Delivery failures and uncertain outcomes

[Independent controls](controls.py) call the unmodified Gorge service outside the Phorge counts. Successful delivery returns 200, a disallowed domain returns 422, and a TLS hostname mismatch and refused connection return 502. Both environments expose one SMTP backend and failed submissions add no copies. SMTP system credentials alone receive 401 on the personal list.

The [lost acknowledgement control](uncertain.py) temporarily selects a disposable SMTPS receiver and allows two retries. The receiver closes after a complete DATA without a final reply. Gorge returns 502 with `ERR_OUTCOME_UNKNOWN`. Only one submission was observed. Reconcile sender and receiver evidence after this result or an interrupted submission before considering another attempt.

## Scope

This revision of Phorge uses its SQL queue with the original publication and mail workers run in stages by `bin/worker execute --active`. The lab uses synthetic accounts and a shared verification sink. External cluster scheduling, leases, recovery retries and actual mailbox ownership require deployment evidence. Keep T02 and T16 deployment acceptance, T17 candidate recovery and the runtime gate review open.
