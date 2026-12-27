# T02.3 Identity scope and sign-off rehearsal

[简体中文](signoff.zh-CN.md) · [Preparation](README.md) · [Identity contract](identity.md) · [Mail history](history.md)

**The simulation passes. The target deployment remains unsigned.** The rehearsal covers `SIM-A` and `SIM-B` in `SIM-Team` under `explicit-history`. Coverage is limited to three sample addresses in the fictional `orchard.test` domain. The `verified-email` comparison uses separate fictional evidence of continuous ownership and is excluded from this scope.

The [joint rehearsal](../rehearsal/README.md) links four role records to the current [scope](../rehearsal/scope.md). `TestOrchardSignoff` checks both the original model and the joint offline result.

| Sample address | After first verification | Between the two offline changes | After reassignment |
|---|---|---|---|
| `a@orchard.test` | A | Blocked. B still has a conflict after verification | Future mail to B, revision 4 |
| `a2@orchard.test` | Unused | Bound after fresh verification by A | Future mail to A, revision 2 |
| `b@orchard.test` | B | Blocked | Still blocked, revision 3 |

## Reproduce

Run from the repository root. The first command needs Python 3.9+ with SQLite, reads only the built-in [SIM-01 inventory](mock.json) and uses temporary databases. The second needs the repository's Go toolchain and race detection support. Neither starts external services.

```sh
python3 -B tests/multiuser/preflight/signoff.py
go test -race -tags multiuser_rehearsal -count=1 -timeout=90s -run '^TestOrchardSignoff$' ./internal/api
```

The [rehearsal](signoff.py) prints one complete JSON document on exit 0. Evidence mismatches or an accepted negative control cause exit 1. Arguments cause exit 2. Neither failure prints a partial report. `source_sha256` pins the T02.1 identity object and the entire T02.2 output using `json.dumps(value, sort_keys=True).encode()`. When the baseline changes, review the affected identity, mail and scope decisions before updating the corresponding digest.

## Read the evidence

| Field | What to check |
|---|---|
| `identity_source` and `identity.cases` | [32 identity cases](identity.md) cover current control, expiry, address changes, conflicts and control store errors. A stale proof leaves only the existing personal mail visible. `SIM-Existing-A` is a separate control |
| `ownership` | Compare seven IDs and body SHA-256 values. The first five keep their owners across the change. `not_delivered` means a future message and `isolated` denotes retained history. On reopening, each user sees two messages and three remain isolated. `audit` references two blocks and one reassignment |
| `participants` | [Two fictional records](participant_mock.py) compare independent expectations with observed results. `SIM-BoxA` and `SIM-BoxB` are separate from each other and from `SIM-Owl`. Each participant sees two IDs and cannot see the other five. Both records have `human_confirmed=false` |
| `proxy` | The [proxy review](proxy_mock.py) checks seven identity cases and three forwarding rules. Trust the private connection peer and restrict backend access to the named proxy. Strip incoming identity fields. Copy only `X-Auth-User`, `X-Auth-Email` and `X-Auth-Email-Verified` on success. Stop on failure or timeout |
| `scope` and `decision` | [Scope rules](scope_mock.py) identify owner, independent reviewer and retest triggers. Expect both `simulation=rehearsal_passed` and `target=not_signed`. Human signatures and approved policies are empty. The public gate stays closed |

`blocked_controls` changes one input per run. All nine variations must fail, covering reusable IDs, shared verification, self-review, added privileges from stale claims, forwarding on timeout, mistaken claims, visibility across mailboxes, missing reassignment audit and reuse of comparison evidence.

The [Go comparison](../../../internal/api/orchard_signoff_test.go) checks synthetic assertions before and after rotation against OwlMail's identity code and policy constants. Network isolation, directory refresh and independent control remain assumptions. The [U0 configuration test](../../../cmd/owlmail/multiuser_u0_test.go) checks the laboratory setup separately. Keep the [previous review](../review.json) intact.

## Keep a separate target record

Use a fresh environment and run reference in a restricted record. Only publish masked references and conclusions. Keep real login evidence and mail in the controlled environment. Exclude simulated evidence from target decisions.

| Role | Evidence to record separately |
|---|---|
| Identity owner | Directory, versions, configuration revision, namespace, ID lifetime, allowed domains and mappings, verification source and validity period |
| Participant A and participant B | Record independent control, visible and hidden sample references before and after rotation, verification period, exceptions and confirmation time separately for each person |
| Platform and mail operators | Private proxy and backend settings, failure and timeout handling, session expiry, actual deliveries and rejections, both offline backups, reassignment audit and full restart |
| Independent reviewer | Reconcile references from one run, open items, included and excluded policies, limits, retest triggers, decision and time |

Stop if current control is unknown. If historical continuity is unknown, retain `explicit-history` and exclude `verified-email`. Combine all applicable entries in `scope.retest_rules`. Changes to identity sources, proxies, mappings, address reuse or policy require T02 and dependent T16 and T17 checks. A namespace change also requires reviewing existing mailbox ownership. A target sign-off, candidate review and release each require their own decision.
