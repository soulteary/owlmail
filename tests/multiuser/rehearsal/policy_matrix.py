"""T02.2. Compare the two original SIM-01 histories without widening the P04 policy."""
from hashlib import sha256

import context19
import history
from history_mock import A, B, ORIGINAL, OTHER, NEW
from lab import require
from rehearsal_common import FIXTURE_SHA256, require_mock
import signoff


PRIMARY = "explicit-history"
COMPARISON = "verified-email"
ROUTES = {ORIGINAL: "SIM-Route-A", OTHER: "SIM-Route-B", NEW: "SIM-Route-A2"}
PAST = {"SIM-Past-A": A, "SIM-Past-B": B, "SIM-Past-A2": A}
NEW_MAIL = {"SIM-Copy-A-01": A, "SIM-Copy-A-02": A, "SIM-Copy-B-01": B, "SIM-Copy-B-02": B}
# The three historical copies are pending only until their respective login.
PENDING = {"before_login": {"SIM-Past-A", "SIM-Past-B"}, "unverified": {"SIM-Past-A", "SIM-Past-B"},
           "blocked": {"SIM-Past-A2"}}


def _stage(row, expected):
    pending = PENDING.get(row["stage"], set())
    owners = {label: ("pending" if label in pending else owner or "isolated")
              for label, owner in row["owners"].items()}
    require(pending <= owners.keys() and all(owners[key] == expected[key] for key in owners.keys() - pending)
            and all(row["owners"][key] is None for key in pending), "Historical stage mismatch")
    visible = {name: sorted(k for k, value in owners.items() if value == name) for name in (A, B)}
    counts = dict(A=len(visible[A]), B=len(visible[B]), pending=len(pending),
                  isolated=list(owners.values()).count("isolated"), total=len(owners))
    require(all(row[key] == value for key, value in counts.items()), "Stage totals disagree")
    return dict(**counts, visible=visible, owners=owners)


def _policy(row, policy):
    # Reassignment changes the destination of *future* mail under both policies.
    past = {key: owner if policy == COMPARISON else "isolated" for key, owner in PAST.items()}
    expected = {**NEW_MAIL, **past}
    require(row["policy"] == policy and set(row["messages"]) == expected.keys(), "Unexpected sample set")
    stages = {stage["stage"]: _stage(stage, expected) for stage in row["stages"]}
    require(len(stages) == 8 and stages["rotated"] == stages["reassigned"], "Historical ownership moved")
    require(all(row[key] is True for key in ("old_logins_invalidated", "conflict_before_reassignment",
                                            "stale_recipient_rejected")), "Rotation control failed")
    require(len(row["continuity"]) == (3 if policy == COMPARISON else 0), "Unexpected historical proofs")
    copies = {}
    for label, message in row["messages"].items():
        checksum = sha256(("Mock content for " + label).encode("ascii")).hexdigest()
        before = stages["rotated"]["owners"].get(label, "not_delivered")
        after = stages["reassigned"]["owners"].get(label, "not_delivered")
        final = stages["reassigned_restart"]["owners"][label]
        require(message["sha256"] == checksum and (message["owner"] or "isolated") == final == expected[label]
                and before == after and before in (final, "not_delivered"), "Copy ownership or digest drift")
        copies[label] = dict(route=ROUTES[message["address"]], sha256=checksum,
                             before=before, after=after, reopened=final)
    routes = {ROUTES[address]: {key: route[key] for key in ("owner", "revision", "state")}
              for address, route in row["routes"].items()}
    audit = [dict(action=entry["action"], route=ROUTES[entry["address"]], revision=entry["revision"],
                  owner=entry["owner"], target=entry["target"], backup_ref=entry["backup_ref"])
             for entry in row["audit"]]
    return dict(stages=stages, copies=copies, routes=routes, audit=audit,
                comparison_only=policy == COMPARISON, continuous_proofs=len(row["continuity"]))


def offline(data):
    require_mock(data)
    replay = history.run()
    digest = signoff._digest(replay)
    require(digest == signoff.BASELINE["T02.2"] and replay["kind"] == "mock"
            and replay["configured_policy"] == data["T02.0"]["claim_policy"] == PRIMARY
            and replay["comparison_only"] == COMPARISON and set(replay["policies"]) == {PRIMARY, COMPARISON}
            and replay["inventory_sha256"] == FIXTURE_SHA256 and replay["public_gate"] == "keep_closed"
            and replay["target_tested"] is False and replay["release_approved"] is False, "Unexpected T02.2 baseline")
    policies = {key: _policy(row, key) for key, row in replay["policies"].items()}
    primary, comparison = policies[PRIMARY], policies[COMPARISON]
    require(all(primary[key] == comparison[key] for key in ("routes", "audit"))
            and all(primary["copies"][k] == comparison["copies"][k] for k in NEW_MAIL),
            "Policy comparison changed current delivery")
    return dict(task="T02.2", kind="mock", run_ref=replay["run_ref"], environment_ref=replay["environment_ref"],
                inventory_sha256=FIXTURE_SHA256, baseline_sha256=digest, configured_policy=PRIMARY,
                comparison_only=COMPARISON, policies=policies, target_tested=False, pilot_approved=False,
                release_approved=False, public_gate="keep_closed")
