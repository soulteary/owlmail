# U1 identity and historical ownership matrix

[简体中文](README.zh-CN.md) · [U0 preparation](../../examples/multiuser/u0/README.md) · [Release criteria](../../docs/en/Multiuser-Release-Readiness.md)

This lab runs Stargate, Warden, Herald, Traefik and Mailpit with disposable directory users. Two independent OwlMail backends exercise the real HTTP, SMTP, storage and claim components in a tagged Go test binary. The normal runtime gate stays closed.

## Reproduce

Use the repository Go version, Python 3.9+, Git, OpenSSL, htpasswd with bcrypt, Compose with `!override` support and a Linux arm64 or amd64 container engine. Reserve an unused `172.31.86.0/24` on a dedicated development host. From the OwlMail repository run the following commands.

```sh
scratch=$(mktemp -d)
git clone --depth 1 --branch v1.8.5 https://github.com/soulteary/stargate.git "$scratch/stargate"
python3 -B tests/multiuser/u1.py --stargate "$scratch/stargate"
```

The [runner](u1.py) checks the fresh checkout against [the upstream pins](../../examples/multiuser/u0/versions.json). Downloads and builds need network access. The runtime networks are internal and publish no host ports. Only the generated subjects and addresses participate. A failed check or timeout exits unsuccessfully. The runner removes its own project volumes, containers, local Stargate image and temporary configuration. Do not share rendered Compose data, mail, codes, identities or browser state.

## Observations on 2026-12-26

macOS arm64, Podman 5.8.3, Compose 5.1.4 and Go 1.27.5. Counts below are visible messages for A / B. Both policies use independent directories and control databases. A moves to a new address and B receives A's original address. B's old route stays blocked.

| Checkpoint | explicit-history | verified-email |
|---|---|---|
| One message each before login | Two pending | Two pending |
| No trusted peer or missing stable subject | HTTP 401 | HTTP 401 |
| A has a subject without verification evidence | Empty inbox, verification required | Empty inbox, verification required |
| A verifies, B's first mailbox visit is verified | 0 / 0, history retained | 1 / 1, A merges and B directly claims |
| One new delivery each and component restart | 1 / 1 | 2 / 2 |
| Block routes, rotate directory, refresh previous logins | HTTP 401 from Stargate | HTTP 401 from Stargate |
| Fresh email challenges, one pending message for A's new address, B still blocked | 1 / 1, B has a conflict | 3 / 2, B has a conflict |
| Offline reassignment to B, one new message each and another restart | 2 / 2 plus three isolated messages | 4 / 3, seven personal messages |

- Traefik strips incoming identity fields. All protected routes use ForwardAuth. The negative controls omit one returned field at a time. They do not manufacture a subject or verification claim. When an email-only directory contact disappears or belongs to someone else, refresh of the previous session requires a new login.
- The [browser checks](identity.cjs) use separate contexts and actual local email challenges. They compare stable identity markers, message IDs, exact subjects, counts and route states across logins and restarts. Looking up the other user's mail returns 404.
- The [Go test](../../cmd/owlmail/multiuser_u1_test.go) stops writers, copies the disposable state and invokes the existing recipient-route command handler for inspection, planning, confirmation and audit verification. Reopening covers the listeners, storage and control database in the test process. The final check counts all seven stored deliveries, including retained history that neither browser can see.
- Use `explicit-history` unless continuous ownership is established. The `verified-email` branch uses only fixture history controlled since creation. Block the old route before recycling an address and independently verify the new owner before assigning future mail.

The shared lab sink does not establish exclusive mailbox access for real people. The SMTP fixture uses loopback STARTTLS with its generated test certificate and does not verify a production CA. T02 still requires deployment evidence for subject stability, address reuse, ownership, proxy boundaries and both policies. Record operator review, role, phase, expected and actual results, counts before and after restart, and unresolved items without personal data. See the [U2 notification matrix](Notifications.md) for the Phorge and Gorge component run. T17 release-binary restart and restore remain separate.
