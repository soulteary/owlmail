"""T02.3 policy scope for SIM-01 only. This module cannot approve a deployment."""
from history_mock import A, B, COPIES, ORIGINAL, OTHER, NEW
from rehearsal_common import FIXTURE_SHA256, require_mock


PRIMARY, COMPARISON = "explicit-history", "verified-email"
ADDRESSES = (ORIGINAL, OTHER, NEW)
# Independently pin the comparison periods. B's later use of ORIGINAL is never covered.
PERIODS = {
    "SIM-Past-A": (ORIGINAL, A, "SIM-Proof-A", 0, 4),
    "SIM-Past-B": (OTHER, B, "SIM-Proof-B", 0, 5),
    "SIM-Past-A2": (NEW, A, "SIM-Proof-A2", 8, 10),
}


def _check_policy(row, policy, namespace):
    routes = {addr: (r["state"], r["owner"]) for addr, r in row["routes"].items()}
    if (row["policy"] != policy or row["subjects"] != [A, B]
            or routes != {ORIGINAL: ("bound", B), OTHER: ("blocked", B), NEW: ("bound", A)}
            or set(row["messages"]) != set(COPIES)
            or any(m["address"] != COPIES[key] or m["owner"] not in (None, A, B)
                   for key, m in row["messages"].items())
            or len(row["audit"]) != 3
            or any(e["namespace"] != namespace or e["address"] not in ADDRESSES
                   or e["owner"] not in (A, B) or e["target"] not in (A, B) for e in row["audit"])):
        raise ValueError("SIM-01 participant, address or namespace mismatch")

    claims = (dict.fromkeys(ADDRESSES, "retained") if policy == PRIMARY else
              {ORIGINAL: "merged", OTHER: "direct", NEW: "merged"})
    proofs = row["continuity"]
    expected = PERIODS.values() if policy == COMPARISON else ()
    if (row["claims"] != claims or not isinstance(proofs, list) or len(proofs) != len(expected)
            or any(type(p["start"]) is not int or type(p["end"]) is not int for p in proofs)
            or {p["address"]: p for p in proofs} != {
                addr: dict(address=addr, subject=user, ref=ref, start=start, end=end)
                for addr, user, ref, start, end in expected}):
        raise ValueError("SIM-01 continuity is limited to the comparison periods")
    for copy_id, (address, subject, _, start, end) in PERIODS.items():
        received = row["received"][copy_id]
        if (COPIES[copy_id] != address or type(received) is not int or not start <= received <= end
                or row["messages"][copy_id]["owner"] != (subject if policy == COMPARISON else None)):
            raise ValueError("SIM-01 history outside the permitted ownership window")


def review(data, replay):
    """Bind the two T02.2 branches to one inventory. Return only synthetic scope."""
    require_mock(data)
    common, identity = data["common"], data["T02.0"]
    namespace = identity["namespace_ref"]
    expected = dict(kind="mock", task="T02.2", environment_ref=common["environment_ref"],
                    run_ref=common["run_ref"], inventory_sha256=FIXTURE_SHA256,
                    configured_policy=PRIMARY, comparison_only=COMPARISON,
                    public_gate="keep_closed", release_approved=False, target_tested=False)
    try:
        if (set(replay) != set(expected) | {"policies"}
                or any(type(replay[k]) is not type(v) or replay[k] != v for k, v in expected.items())
                or set(replay["policies"]) != {PRIMARY, COMPARISON}):
            raise ValueError("Expected the unapproved SIM-01 history replay")
        for policy, row in replay["policies"].items():
            _check_policy(row, policy, namespace)
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid SIM-01 scope evidence") from exc

    return {
        **expected, "task": "T02.3", "config_ref": common["config_ref"], "namespace": namespace,
        "domain_ref": identity["domain_ref"], "domain": "orchard.test", "domain_wide": False,
        "subjects": [A, B], "addresses": list(ADDRESSES), "blocked_addresses": [OTHER],
        "identity_owner_ref": identity["identity_owner_ref"], "reviewer_ref": common["reviewer_ref"],
        "simulated_policies": [PRIMARY], "excluded_policies": [COMPARISON], "approved_policies": [],
        "retest_rules": [
            {"changes": ["identity_source", "namespace", "trusted_proxy", "subject_lifecycle",
                         "address_mapping", "address_reuse", "claim_policy", "continuity", "scope"],
             "retest": ["T02", "dependent_T16", "dependent_T17"]},
            {"changes": ["namespace"], "retest": ["existing_mailbox_ownership"]},
            {"changes": ["phorge", "gorge", "routing", "queue", "lease", "ledger", "retry_policy"],
             "retest": ["T16", "T17_delivery_restart_reconciliation"]},
            {"changes": ["volume", "backup_tool", "runtime_identity", "certificate_restore"],
             "retest": ["T17.3", "affected_identity_tls_delivery"]},
            {"changes": ["commit", "build_flags", "binary", "image_digest"],
             "retest": ["pin_artifacts_again", "affected_T17", "target_end_to_end"]},
        ],
    }
