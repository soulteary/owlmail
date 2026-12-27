# T02.1 · Identity assertions and mailbox ownership

[Run the rehearsal](README.md) · [简体中文](identity.zh-CN.md) · [SIM-01 identity inventory](../preflight/identity.md)

From the repository root, run the identity regression tests and then the combined offline rehearsal.

```sh
python3 -OB tests/multiuser/rehearsal/test_identity.py
python3 -B tests/multiuser/rehearsal/run.py
```

## Review the 32 simulated decisions

Inspect `offline.T02.1.cases`. The [checker](identity.py) compares the status, forwarding decision, delivery state, history state and visible copies for each [model case](../preflight/identity_mock.py). SIM-01 assumes exclusive control of separate channels `SIM-BoxA` and `SIM-BoxB`. Both original routes must agree with the T16.1 recipient mapping.

| Simulated decision | Cases | What to check |
|---|---:|---|
| `unauthorized` | 4 | An untrusted peer, failed authentication, missing subject or changed subject at refresh yields 401 |
| `unavailable` | 2 | Authentication timeout stops forwarding. Control database failure occurs downstream. Both yield a simulated 503 |
| `unbound` | 1 | A subject without an email sees an empty personal mailbox |
| `verification_required` | 21 | Missing proof, incorrect source or channel, failed challenges, local-part case or plus-tag differences, future proof and expired proof cannot create a binding |
| `bound` | 3 | A and B each see zero copies after initial verification. Existing proof is valid at 86,399 seconds |
| `conflict` | 1 | The original A route stays with A when B presents that address |

The [proxy model](../preflight/proxy_mock.py) checks connection peers, restricted backend ingress, removal of client identity fields and the successful response allowlist. Changing the address at directory refresh clears proof even if the original address returns. Proof expires at 86,400 seconds. The offline control `SIM-Existing-A` is separate from the seven-message fixture.

## Review local observations

Supply both `--candidate` and `--gated` as shown in the [run instructions](README.md). Inspect `loopback.T02.1`. The P04 review binary receives synthetic assertions on loopback only.

1. Start with two pending historical copies. A request without identity returns 401. A sees zero copies with either an unverified address or a subject alone. Both routes remain `pending` at revision 1.
2. Under `explicit-history`, A and B each see `bound`, `retained` and zero visible copies after verification. B sees `conflict` when presenting A's original address. Read-only checks confirm both routes retain their original owners at revision 2.
3. `after_delivery` reuses B's T16.1 copy `SIM-Copy-B-01`. Three unverified assertions represent expiry, a temporary change to A2 and a return to B's address. All require verification. B sees only the same copy, A gets 404 by ID and no A2 route appears.

The local run observes OwlMail after it receives an assertion. Independent control, deployed proxy and directory behavior, actual expiry, authentication timeouts and control database failure still require target evidence. The report retains `target_tested=false`. This step performs no reassignment or sign-off.
