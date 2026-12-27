# T02.0–T02.1 · Identity preparation and email assertion simulation

[Preflight checklist](README.md) · [简体中文](identity.zh-CN.md) · [Identity contract](../../../docs/en/Stargate-Identity-Contract.md) · [Deployment guidance](../../../docs/en/Stargate-Deployment.md)

**Waiting for target deployment evidence.** The identity administrator coordinates the inventory. A and B confirm their verification channels separately. Platform and mail operators review both paths. T02.0 determines readiness for integration tests. T02.1 here covers only an [offline simulation](#t021-offline-simulation). The [public startup gate](../../../internal/config/mode.go) stays closed.

## Lab baseline

- The [U0 pins](../../../examples/multiuser/u0/versions.json) select Stargate v1.8.5 (`245bce12ba70`). Its [Compose file](https://github.com/soulteary/stargate/blob/245bce12ba7044cd646e5d6d853bf74ff7ff967e/examples/full-stack/compose.yml) matches the Warden 1.9.3 and Herald 1.9.2 image references and specifies Traefik v3.7.12. This comparison covers source and configuration only.
- The [U0 overlay](../../../examples/multiuser/u0/compose.yaml) requires explicit IDs. The [generator](../../../examples/multiuser/u0/prepare.py) sets the proxy allowlist and creates two synthetic users. The [U1 browser](../browser.cjs) uses separate sessions with one shared Mailpit inbox. Independent human control remains unproven.
- The [seven-message U1 matrix](../README.md) covers both policies, rotation and reassignment. The [candidate run](../Candidate-CLI.md) also restarted the processes. [Omitting a claim](../u1.py) tests only downstream behavior. The live evidence source, expiry and network boundary still require target checks.

## T02.0 · Repeat the SIM-01 inventory

Run `python3 -B tests/multiuser/preflight/inventory_mock.py` from the repository root. The [offline inventory](inventory_mock.py) reads the fixed fixture, checks the six reviewed U0–U2 source files and joins [participant records](signoff.md) to the [business delivery routes](delivery.md). Run it without arguments. Changes to the lab inputs require another review. The command never reads deployment records or contacts a service.

In `tasks["T02.0"]`, match each verification channel to its own subject. Two separate fictional channels are an assumption. The original U1 lab shared Mailpit. The inventory uses route aliases and omits email addresses.

| Route | Original use | After reassignment |
|---|---|---|
| `SIM-Route-A` | A | B receives future mail only, revision 4 |
| `SIM-Route-A2` | Replacement for A | A receives future mail, revision 2 |
| `SIM-Route-B` | B | Blocked, revision 3, no future recipient |

Under `explicit-history`, A and B each keep two copies and three earlier copies remain isolated. The comparison policy grants no target rights. `target.status` stays `not_signed` with empty `approved_policies` and `human_signatures`. The restricted inventory below still needs independent human evidence.

## Target inventory

Link restricted records to an environment and run. Publish only role codes, versions, conclusions and evidence references. Keep identities, addresses, raw headers, codes, credentials and messages private.

| Owner | Evidence needed to schedule tests |
|---|---|
| Identity administrator | Record deployed directory, Warden, Herald, Stargate and proxy versions and configuration revisions. Fix a namespace per authority. Warden requires `REQUIRE_EXPLICIT_USER_ID=true` and returns `user_id`. Document how IDs survive email and phone changes and remain retired after account closure. |
| A, B and mail operations | Each person confirms exclusive access to a working verification mailbox. Record A's original and replacement addresses, B's original address and the reuse plan privately. Trace both paths below, including authoritative alias mappings. [Address normalization](../../../internal/mailbox/address.go) preserves local-part case and `+tag` and normalizes only the domain. |
| Identity and platform operations | Record the assertion source, lifetime and refresh rules. Restrict the [proxy boundary](../../../internal/identity/proxy.go) to actual private connection peers. Keep the backend private. Strip incoming identity fields and copy only `X-Auth-User`, `X-Auth-Email` and `X-Auth-Email-Verified` from successful ForwardAuth responses. Stop forwarding on authentication failure or timeout. |
| OwlMail operations and independent reviewer | Record policy scope, pending retention, ownership history, reuse owner and the offline backup window. Review [offline routing](../../../docs/en/Recipient-Route-Operations.md). Block the old route, verify the next holder and use a fresh revision to reassign future delivery separately. History stays with its original owner or in isolation. |

**Verification mail** follows Warden's explicit identity → Stargate → Herald email challenge → A's or B's independently accessible mailbox. A pending OwlMail inbox cannot be the only way to receive a login code.

**Business mail** follows Phorge's notification address → Gorge → TLS SMTP envelope recipient → OwlMail route. Match the asserted address to the final recipient. The SMTP system account only submits mail.

### Restricted ownership record

Copy the table into the restricted record. The first two columns describe the U1 scenario. Participants and the identity administrator confirm the last two columns. Blank cells remain pending.

| Address code | Planned change | Verified holder or block at reuse | Control evidence reference and period |
|---|---|---|---|
| A original | A → blocked → B for new mail only | | |
| A replacement | Bind after A verifies | | |
| B original | B → remain blocked | | |

### SIM-Orchard · SIM-01 mock scenario

**These fictional inputs and expected results carry no deployment acceptance credit.** Use the U0 identity versions above and `explicit-history` for `SIM-Domain` (`orchard.test`). Assume all seven business messages remain within retention. Counts show A / B and exclude verification mail.

| Step | Mock input | Expected result |
|---|---|---|
| 1 · Identity | `SIM-Directory` uses one namespace, `SIM-Team`. Two independent participants use `SIM-A` and `SIM-B`. | Subjects differ and each ID survives address changes. |
| 2 · Two paths | Upstream routes Herald challenges for `a@orchard.test` and `b@orchard.test` to private `SIM-BoxA` and `SIM-BoxB` respectively. | Each person sees only their challenge. `SIM-Routes` preserves the business address. The login assertion, Phorge notification address and SMTP envelope recipient match exactly. |
| 3 · First login | Deliver one message to each original address. A visits with an unverified email, then verifies. B verifies before the first visit. | A starts at `verification_required`. Both become `bound`, with 0 / 0 visible and two isolated messages. |
| 4 · New mail | Deliver one new message each and restart. | Each participant sees only their new message, 1 / 1. |
| 5 · Block | Pause affected delivery, stop writers, back up and block both original routes offline. Pre-deliver one message to A's replacement, `a2@orchard.test`. | Both original routes reject delivery. The new address has one pending message. Counts stay at 1 / 1. |
| 6 · Rotate | Update the directory and invalidate old evidence. Route challenges for the replacement to `SIM-BoxA` and for A's original address to `SIM-BoxB`. Both verify again. | A's new address binds. B still sees `conflict` on A's original address. Counts stay at 1 / 1 with three isolated messages. |
| 7 · Reassign | Confirm B's control, stop writers and back up again. Use the latest revision to reassign only future delivery at A's original address to B. Deliver one message to each current address and restart. | Counts reach 2 / 2 with three isolated messages. A keeps prior personal mail. B's original route stays blocked. Each lookup of the other person's message by ID returns 404. |
| 8 · Separate negative case | Repeat step 2 with a single verification inbox that both people can read. | Distinct addresses do not establish independent control. Block T02.0 and stop before claiming or reassignment. |

## T02.1 offline simulation

Run the combined rehearsal at the repository root. Only fictional [SIM-01](mock.json) inputs participate. It never reads real sessions, sends verification codes or contacts identity services.

```sh
python3 -B tests/multiuser/preflight/rehearse.py
```

The [identity model](identity_mock.py) follows the [proxy contract](../../../internal/identity/proxy.go) and [mailbox states](../../../internal/mailbox/status.go). The [tests](test_identity_mock.py) check the outcomes below. Each `status` is simulated and `visible` lists synthetic copy IDs only.

| Inspect `cases` | Expected behavior |
|---|---|
| `untrusted_peer`, `auth_failed`, `missing_subject` | 401. Strip incoming identity fields and copy only approved fields from successful responses. Stop forwarding on authentication timeout. The model represents unavailability as 503. |
| `no_email`, `missing_evidence` | Respectively `unbound` and `verification_required`. An empty inbox acquires no routes. Mismatches in subject, channel, challenge, inbox, local-part case or plus tag cannot bind an address. |
| `non_session`, `non_warden`, `wrong_version` | The pinned version requires version 1 Herald email evidence in a Warden session. All three cases yield `verification_required`. |
| `verified_a`, `verified_b` | Both show `bound` and `retained`. The independent `verified_routes` snapshot contains two future routes immediately before step 4. Both older messages remain isolated. |
| `before_expiry`, `expired`, `email_changed`, `email_restored` | Evidence is valid 86,399 seconds after verification and expires at 86,400 seconds. A detected change clears it even if the original address returns. The existing subject sees only its own `SIM-Existing-A`. |
| `subject_changed`, `conflict`, `control_unavailable` | A different subject on refresh returns 401. A route conflict leaves ownership unchanged. An unavailable control store returns 503 and exposes no personal mail. |

Existing mail and conflict checks are separate controls outside the seven-message count. Namespace, ID retirement and independent control remain assumptions. Verify directory lifecycle, network boundaries and both participants' confirmations in the deployment. T02.1 performs no address reassignment.

## Decision

1. [Pinned Stargate](https://github.com/soulteary/stargate/blob/245bce12ba7044cd646e5d6d853bf74ff7ff967e/src/internal/handlers/verified_email.go#L72-L124) checks the successful email challenge, subject and exact address. Evidence lasts at most [24 hours](https://github.com/soulteary/stargate/blob/245bce12ba7044cd646e5d6d853bf74ff7ff967e/src/internal/config/config.go#L18-L19) from verification. Sliding access never renews it. The example's 30 seconds controls directory refresh. [A detected address change](https://github.com/soulteary/stargate/blob/245bce12ba7044cd646e5d6d853bf74ff7ff967e/src/internal/handlers/auth_refresh.go#L53-L72) clears the evidence. Confirm the deployed settings separately.
2. A shared verification inbox, a directory address alone or uncertain current control blocks T02.0 and automatic claims. If only historical continuity is unknown, configure `explicit-history`. Verification binds future delivery while isolated history remains subject to retention. Restrict [`verified-email`](../../../internal/mailbox/store.go) to the scope with continuous ownership throughout the pending window.
3. Keep missing inputs pending. Complete T02.0 after reviewing all evidence in the table. Once T17.0 has an isolated candidate, schedule T02.1 live checks. T02.2 covers history and reuse. T02.3 separately approves scope. Keep the U1 runner away from existing deployments because it removes its temporary volumes.
