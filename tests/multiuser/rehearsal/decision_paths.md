# T17.5 · Hypothetical opening and distribution paths

[简体中文](decision_paths.zh-CN.md) · [Joint rehearsal](README.md) · [Implementation](decision_paths.py) · [Offline tests](test_decision_paths.py)

**All three written choices are hypothetical.** `rehearse` accepts only the fixed SIM-Orchard / SIM-01 inventory. `hypothetical_steps` lists the requirements assumed in an example. `would_require_next` names the next required record. A `null` value marks the end of that branch. The exercise performs no A01 pilot, A02 rollout, signing, distribution, deployment or activation.

| Written choice | Requirements and stopping point |
| --- | --- |
| `keep_closed` | Record the decision to stay closed. No downstream actions follow. |
| `limited_pilot` | Assume independent review with no blockers, candidate review and a written choice. Require named participants and a separate pilot deployment scope. Check login before delivery. Stop after A01. |
| `public_open` | Require the two-person pilot. After A01, check the distribution record and release artifacts, then require a separate deployment record. Check the pair, one group and the bounded scope in that order. |

Nine examples stop at distinct decision points. A candidate review still needs a written choice. An opening decision still needs a pilot scope. A distribution record still needs checks of the release page, signature, checksums, manifest, provenance, image aliases, downloads and standalone upgrade and rollback. Each rollout step requires checks of login, delivery, backlog, quota and alerts.

The new hypothetical roles `SIM-Maintainer` and `SIM-Deploy` represent the maintainer and deployment operator. The existing `SIM-QA` and `SIM-Release` represent independent review and distribution. The pilot uses SIM-A and SIM-B under `explicit-history` in a separate project and designated domain. Wider scopes are symbolic. `SIM-Hypothetical-Artifact` names no actual build and cannot promote a lab binary.

Each requirement binds its choice, environment, run, configuration, scope and artifact placeholder by digest. Sixteen negative controls check omissions, ordering, role reuse and scope expansion. Run from the repository root.

```sh
python3 -BO -m unittest discover -s tests/multiuser/rehearsal -p 'test_decision_paths.py'
```
