# T02.3 · Identity and proxy owner records

[简体中文](authority.zh-CN.md) · [Joint rehearsal](README.md) · [T02.1 decisions](identity.md) · [Identity contract](../preflight/identity.md)

Run from the repository root. The first command prints the joint JSON report. The second checks the two owner records and the conditions that must stop the rehearsal.

```sh
python3 -B tests/multiuser/rehearsal/run.py
python3 -B -m unittest discover -s tests/multiuser/rehearsal -p test_authority.py
```

## Offline evidence

Inspect `offline.T02.3.authorities`. The fixture assigns separate roles to the two owners, the reviewer and the two participants. Each record has its own reference and evidence digest. Both share one environment, run, configuration, namespace and policy.

| Record | Mock owner | Checks |
|---|---|---|
| `identity` | `SIM-Identity` | Identity source versions, directory, subject lifecycle, separate verification channels, notification mapping, address recycling, assertion lifetime and 32 decisions |
| `proxy` | `SIM-Platform` | Private peer origin, trusted proxy and backend mapping, removal of incoming identity fields, copying only three allowed fields on authentication success and stopping on failure or timeout |

The model assumes non-reusable subject IDs. `SIM-BoxA`, `SIM-BoxB` and the business inbox must be distinct. A change of address, a return to the original address or expiry at 86,400 seconds requires fresh evidence. A timeout stops at the proxy. An unavailable control database stops processing downstream. Both return 503. The simulated `assertion_ttl_seconds` field gives no approval window.

## Process observations

Prepare both pinned programs using the [joint guide](README.md), then inspect `loopback.T02.3.authorities`. The lab maps `SIM-Team` and `SIM-Domain` to `main` and `example.test`. The `proxy.downstream` record checks the loopback bindings, peer range, three identity header mappings, recipient domain, single policy and TLS requirements. Only fixed fields enter the profile digest. Dynamic ports, account material and certificates stay private.

OwlMail rejects an absent identity with 401. Both first logins keep prior mail hidden. B retains the same first notification after evidence expires or the address changes. The lab checks blocked routes and the outcome of reassignment. The upstream identity, directory, clock and proxy are simulated. The flags `directory_tested`, `assertion_age_measured` and `upstream_tested` stay `false`.

`matches=true` means the fixed observations agree. Both records retain `human_confirmed=false` and `target_tested=false`. Deployment review still needs separate owner evidence for the identity lifecycle, independent control, refresh timing, proxy behavior and backend ingress, followed by an independent review of scope.
