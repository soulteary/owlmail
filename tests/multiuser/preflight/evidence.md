# P01 · Historical rehearsal and target evidence

[简体中文](evidence.zh-CN.md) · [Inventory guide](README.md) · [Target template](target.example.json) · [Evidence index template](evidence.example.json)

**The strongest result of these offline checks is `needs_human_review`.** An independent reviewer verifies the underlying records, mailbox control, artifact provenance and decisions. The tools never access services, follow evidence references, approve a pilot or release, or enable multiuser startup.

## Replay SIM-Orchard / SIM-01

Run from the OwlMail root with Python 3.9 or newer.

```sh
python3 -B tests/multiuser/preflight/release_review.py
python3 -B -m unittest discover -s tests/multiuser/preflight
```

The [rehearsal](release_review.py) uses the fixed mock inputs and the [v0.16.0 record](sim-01.v0.16.0.json). The record captures the version, operation counts, normalized OpenAPI and historical review digests, and U0 pins at the [release commit](https://github.com/soulteary/owlmail/commit/2f569bb624733afa58758d91e919e7a80231c613). Changing a field fails the replay. The top-level `commit` identifies the release. `historical_pins.owlmail` belongs to the older U0 lab.

The [separate regression](test_release_review.py) checks the current VERSION against OpenAPI, the public startup gate and integration pins. At source version 0.16.0 it also compares the complete reference set with the snapshot. When the live contract changes, review the live assertions and keep the historical `keep_public_gate_closed` decision intact. Neither the rehearsal's two text fixtures nor the P02 lab executables establish deployment acceptance.

## Index one target review

Keep private copies of both templates outside the repository, one pair per environment, run, platform and delivery format. Use opaque references and digests. Keep personal data, verification codes, credentials, raw settings and email in their controlled systems. The commands take local paths to the copies.

1. Fill the `kind=target` inventory using the [inventory rules](README.md). Keep unknowns as `null` and use `check.py` to list gaps.
2. Capture the full inventory digest when each underlying record is created. The checker uses SHA-256 over UTF-8 encoded Python `json.dumps(value, sort_keys=True)` after parsing. Input spacing, newlines and key order have no effect.
3. In the `kind=target_evidence` index, enter references and digests from the original records. If the environment, policy, settings or artifacts change, create a new run and retest the affected paths. Never replace an older record's digest to make it match.

```sh
python3 -B tests/multiuser/preflight/check.py "$TARGET_INVENTORY"
python3 -B tests/multiuser/preflight/evidence.py --inventory-sha256 "$TARGET_INVENTORY"
python3 -B tests/multiuser/preflight/evidence.py "$TARGET_INVENTORY" "$TARGET_EVIDENCE"
```

| Index field | Required match |
|---|---|
| `artifacts` | T17.0 platform, delivery format, manifest reference and the candidate and gated binary digests. Record both platform manifest digests for OCI. Leave each as `null` for binary delivery |
| `T02`, `T16`, `T17` | Identity, notification and candidate recovery records. Each must match the environment, run, configuration and independent reviewer in `common`. For `owner_ref` use `identity_owner_ref`, `delivery_owner_ref` and `release_owner_ref` respectively |
| `inventory_sha256` | The target inventory digest captured with each record. Use the second command for a complete inventory. Retest and record new results when the final candidate replaces the integration build |
| `evidence_ref`, `signoff_ref` | Separate identifiers for each restricted record and signoff. Distinguish entries even in a shared dossier. T17 points to the independent review. The release decision is separate |

The reviewer must be independent of the owners and the two participants. The checker rejects `SIM-` references, SIM-01 text fixture hashes, duplicate JSON keys, unknown fields and embedded approvals. Two empty templates produce exit `1`. Exit `2` indicates an invalid file, structure or value. Exit `1` indicates gaps or blocking inconsistencies. Exit `0` means that the requested check is ready for manual review. Digest mode checks the target inventory alone. The full index check emits fixed labels only and cannot prove a referenced document exists. Both modes keep `release_approved=false` and `pilot_approved=false`.

The target artifact fields also reject the four known [P02 program digests](p02.v0.16.0.json). Reviewers still need to establish the origin of any other files.
