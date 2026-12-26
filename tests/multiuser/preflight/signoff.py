"""T02.3 reviews the fixed SIM-01 evidence. It cannot accept or sign a target record."""
from copy import deepcopy
from hashlib import sha256
import json
import sqlite3
import sys

import check
import history
import identity_mock
import participant_mock
import proxy_mock
import scope_mock
from rehearsal_common import FIXTURE_SHA256, require_mock


# Pin the previously reviewed SIM-01 outputs, not their formatting or local paths.
# T02.1 is the identity section alone. T02.2 includes the comparison branch.
BASELINE = {
    "T02.1": "e4b7630f305890d21dff2aaa9f99e47a9a9676433857e6a90019192cdf056a7c",
    "T02.2": "537a0527d3d38ad959eda1296ed6790dfb288ebd4bccb148f1b82f8c6d3055cd",
}


def _digest(source):
    return sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()


def _ownership(row):
    """Only the primary policy is in scope. Keep undelivered and isolated copies distinct."""
    before, after, final = (stage["owners"] for stage in row["stages"][-3:])
    if before != after or any(final[key] != owner for key, owner in before.items()):
        raise ValueError("Historical ownership changed")
    copies = {}
    for key, message in row["messages"].items():
        copies[key] = dict(address=message["address"], sha256=message["sha256"],
                           before=before.get(key, "not_delivered") or "isolated",
                           after=after.get(key, "not_delivered") or "isolated",
                           reopened=final[key] or "isolated")
    fields = ("audit_id", "backup_ref", "route_id", "revision", "address", "action", "owner", "target", "state")
    return dict(policy=row["policy"], copies=copies, routes=row["routes"],
                audit=[{k: event[k] for k in fields} for event in row["audit"]])


def _review(data, identity, replay):
    """Reconcile the three independent views before constructing any decision."""
    require_mock(data)
    scope = scope_mock.review(data, replay)
    proxy = proxy_mock.review(data, identity)
    participants = participant_mock.review(data, replay)
    cfg = data["T02.0"]
    if (scope["kind"] != "mock" or scope["target_tested"] is not False or scope["release_approved"] is not False
            or scope["public_gate"] != "keep_closed" or scope["namespace"] != proxy["namespace"]
            or scope["config_ref"] != proxy["config_ref"] or proxy["kind"] != "mock"
            or scope["reviewer_ref"] in (scope["identity_owner_ref"], proxy["owner_ref"])
            or scope["approved_policies"] or scope["domain_wide"] is not False
            or scope["simulated_policies"] != [cfg["claim_policy"]]
            or scope["excluded_policies"] != ["verified-email"]
            or proxy["target_tested"] is not False or not proxy["checks"]
            or not all(value is True for value in proxy["checks"].values())):
        raise ValueError("Invalid SIM-01 review boundary")
    for name in ("email_changed", "email_restored", "expired"):
        case = identity["cases"][name]
        if (case["delivery_state"] != "verification_required" or case["history_state"] != "none"
                or case["visible"] != ["SIM-Existing-A"]):
            raise ValueError("Expired or changed evidence added privileges")
    if (set(participants) != set(scope["subjects"]) or len(participants) != 2
            or len({r["record_ref"] for r in participants.values()}) != 2):
        raise ValueError("Two separate participant records required")
    primary = replay["policies"][cfg["claim_policy"]]
    for role in ("a", "b"):
        subject = cfg["participant_" + role + "_ref"]
        record = participants[subject]
        if (record["kind"] != "mock" or record["human_confirmed"] is not False
                or record["subject"] != subject or record["run_ref"] != scope["run_ref"]
                or record["channel_ref"] != cfg["channel_" + role + "_ref"]
                or record["policy"] != cfg["claim_policy"] or record["matches"] is not True
                or record["expected"] != record["observed"]
                or identity["verified_routes"][record["original_address"]] != subject
                or primary["routes"][record["current_address"]]["owner"] != subject):
            raise ValueError("Participant and mailbox evidence disagree")
    sources = {"T02.1": _digest(identity), "T02.2": _digest(replay)}
    if sources != BASELINE:
        raise ValueError("SIM-01 evidence changed. Review the prior stages again")
    refs = ("versions_ref", "directory_ref", "assertion_expiry_ref", "notification_mapping_ref",
            "recycling_plan_ref", "stable_nonreused_id", "independent_control")
    return dict(source_sha256=sources, identity_source={k: cfg[k] for k in refs},
                scope=scope, proxy=proxy, participants=participants,
                identity=identity, ownership=_ownership(primary))


def _negative_controls(data, identity, replay):
    """Change one fact per copy. The real evidence must remain untouched."""
    changes = (
        ("reusable_id", lambda d, i, h: d["T02.0"].update(stable_nonreused_id=False)),
        ("shared_verification", lambda d, i, h: d["T02.0"].update(channel_b_ref=d["T02.0"]["channel_a_ref"])),
        ("self_review", lambda d, i, h: d["common"].update(reviewer_ref=d["T02.0"]["identity_owner_ref"])),
        ("old_proof_grants_access", lambda d, i, h: i["cases"]["email_changed"].update(delivery_state="bound")),
        ("timeout_forwarded", lambda d, i, h: i["cases"]["auth_timeout"].update(forwarded=True)),
        ("mistaken_claim", lambda d, i, h: h["messages"]["SIM-Past-A"].update(owner="SIM-A")),
        ("cross_mailbox", lambda d, i, h: h["stages"][-1]["owners"].update({"SIM-Copy-A-01": "SIM-B"})),
        ("missing_reassignment", lambda d, i, h: h["audit"].pop()),
        ("comparison_as_proof", lambda d, i, h: h["continuity"].append({"ref": "SIM-Proof-A"})),
    )
    rejected = []
    for name, change in changes:
        inventory, cases, result = deepcopy((data, identity, replay))
        change(inventory, cases, result["policies"]["explicit-history"])
        try:
            _review(inventory, cases, result)
        except ValueError:
            rejected.append(name)
        else:
            raise ValueError("A sign-off control unexpectedly passed")
    return rejected


def run():
    data = check.read(check.HERE / "mock.json")
    require_mock(data)
    identity, replay = identity_mock.run(data), history.run()
    evidence = _review(data, identity, replay)
    blocked = _negative_controls(data, identity, replay)
    common = data["common"]
    return dict(task="T02.3", kind="mock", environment_ref=common["environment_ref"],
                run_ref=common["run_ref"], config_ref=common["config_ref"], inventory_sha256=FIXTURE_SHA256,
                default_mode="standalone", public_gate="keep_closed", release_approved=False, target_tested=False,
                decision=dict(simulation="rehearsal_passed", target="not_signed", human_signatures=[],
                              target_evidence_required=["subject_lifecycle", "independent_control",
                                                        "directory_refresh", "proxy_and_backend",
                                                        "live_delivery_and_reassignment", "independent_review"]),
                blocked_controls=blocked, **evidence)


def main(args):
    if args:
        print("Run the SIM-01 sign-off rehearsal without arguments.", file=sys.stderr)
        return 2
    try:
        result = run()
        output = json.dumps(result, sort_keys=True, indent=2)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, sqlite3.Error, RecursionError):
        print("T02.3 failed. Check the fixed evidence and run the offline tests.", file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
