"""Join the SIM-01 mailbox views and route operations to the fixed primary history."""
import context19
import history
from history_mock import A, B, ORIGINAL, OTHER, NEW
from lab import require
from policy_matrix import PRIMARY, COMPARISON, ROUTES
from rehearsal_common import FIXTURE_SHA256
import signoff


# The original offline model groups some steps. The CLI observes the two
# offline edits and the first delivery/restart boundaries separately.
STAGES = {
    "pending": "before_login", "first_login": "verified", "bound": "new_mail_restart",
    "first_restart": "new_mail_restart", "blocked": "new_mail_restart",
    "pending_a2": "blocked", "rotated": "rotated", "reassigned": "reassigned",
    "future": "reassigned_restart", "restart": "reassigned_restart",
}


def primary(matrix, reference, auth, receipt):
    """Never pass the historical comparison branch to a serving process."""
    require(matrix["configured_policy"] == reference["policy"] == auth["claim_policy"] == PRIMARY
            and matrix["comparison_only"] == COMPARISON
            and matrix["baseline_sha256"] == signoff.BASELINE["T02.2"]
            and matrix["inventory_sha256"] == FIXTURE_SHA256 and matrix["kind"] == "mock"
            and matrix["public_gate"] == "keep_closed"
            and all(matrix[k] is False for k in ("target_tested", "release_approved", "pilot_approved")),
            "Not a SIM-01 primary history")
    selected = matrix["policies"][PRIMARY]
    require(selected["comparison_only"] is False and selected["continuous_proofs"] == 0
            and matrix["policies"][COMPARISON]["comparison_only"] is True, "Policy scope changed")
    expected = {}
    for label, row in reference["copies"].items():
        expected[label] = {key: row[key] for key in ("sha256", "before", "after", "reopened")}
        expected[label]["route"] = ROUTES[row["address"]]
    sample = expected[receipt["record"]["copy_id"]]
    require(selected["copies"] == expected and sample["sha256"] == receipt["copy_sha256"]
            and sample["reopened"] == auth["verified_routes"][sample["route"]] == receipt["owner"] == B,
            "Delivery does not belong to the expected identity")
    routes = {row["id"]: {k: row[k] for k in ("owner", "revision", "state")}
              for row in reference["routes"].values()}
    audit = [dict(action=r["action"], route=r["route_id"], revision=r["revision"],
                  owner=r["owner"], target=r["target"], backup_ref=r["backup_ref"]) for r in reference["audit"]]
    require(routes == selected["routes"] and audit == selected["audit"], "Route or checkpoint reference changed")
    return selected


def access(client, ids, expected, *, reassigned=False):
    """A new verified destination must not unlock any historical messages."""
    prior = _view(client, ids, expected, current_address=False)
    if reassigned:
        require(_view(client, ids, expected, current_address=True) == prior,
                "Address verification changed personal access")
    return prior


def _view(client, ids, expected, *, current_address):
    require(set(ids) == set(expected["owners"]) and len(set(ids.values())) == len(ids),
            "Unexpected sample set for mailbox checks")
    summary = {}
    for user, subject in (("a", A), ("b", B)):
        labels = expected["visible"][subject]
        alias = "a2" if subject == A else "a"
        claim = dict(verified=current_address, alias=alias if current_address else user)
        box = client.mailbox(user, labels, **claim)
        for label, key in ids.items():
            if label in labels:
                require(box[label]["id"] == key, "Listed copy changed")
                detail = client.get("/emails/{id}", user, id=key, **claim)
                require(detail["id"] == key and detail["subject"] == label, "Unexpected personal copy")
            else:
                for resource in ("/emails/{id}", "/emails/{id}/raw"):
                    client.http("GET", resource, user, id=key, status=404, **claim)
        summary[subject] = dict(visible=sorted(box), hidden=sorted(set(ids) - set(box)))
    return summary


def status(client, user, alias, delivery, history_state="none", verified=True):
    row = client.get("/me/mailbox", user, alias=alias, verified=verified)
    require((row["mailbox_state"], row["delivery_state"], row["history_state"]) ==
            ("ready", delivery, history_state), "Unexpected mailbox state during address rotation")
    return dict(delivery_state=row["delivery_state"], history_state=row["history_state"])


def old_claims(client):
    return {subject: status(client, user, user, "conflict") for user, subject in (("a", A), ("b", B))}


def rotate(client):
    # First an unverified address change, then independent SIM-01 evidence.
    before = {A: status(client, "a", "a2", "verification_required", verified=False),
              B: status(client, "b", "a", "verification_required", verified=False)}
    fresh = history._rotate(context19.load())
    require(fresh == {NEW: A, ORIGINAL: B} and OTHER not in fresh, "Missing new address verification")
    verified = {A: status(client, "a", "a2", "bound", "retained"),
                B: status(client, "b", "a", "conflict")}
    return dict(before_verification=before, verified_before_edit=verified, independent_mock_proofs=True)


def current(client):
    # The new holder receives future deliveries but no retention status for A's old mail.
    return {A: status(client, "a", "a2", "bound", "retained"), B: status(client, "b", "a", "bound")}


def reconcile(primary, copies, audit, views, receipt):
    require(set(copies["stages"]) == set(STAGES) and set(views) == set(STAGES) - {"pending"}
            and set(copies["copies"]) == set(primary["copies"])
            and copies["ics_sha256"] == receipt["ics_sha256"]
            and all(copies[k] is True for k in ("stable_ids", "stable_eml", "stable_mailboxes", "stable_envelopes")),
            "Incomplete copy observations")
    for name, model in STAGES.items():
        expected = primary["stages"][model]
        row = copies["stages"][name]
        require(row["owners"] == expected["owners"] and row["isolated"] == expected["isolated"]
                and row["pending"] == expected["pending"] and row["visible"] == {A: expected["A"], B: expected["B"]},
                "Historical assignment changed")
        if name != "pending":
            for subject in (A, B):
                shown = expected["visible"][subject]
                hidden = sorted(set(expected["owners"]) - set(shown))
                require(views[name][subject] == dict(visible=shown, hidden=hidden), "Personal view drift")
    for label, row in primary["copies"].items():
        copy = copies["copies"][label]
        require((copy["owner"], copy["route"], copy["body_sha256"]) ==
                (row["reopened"], row["route"], row["sha256"]), "Final copy mismatch")
    expected_actions = [dict(action=r["action"], route=r["route"], revision=r["revision"], audited=True)
                        for r in primary["audit"]]
    transitions = [dict(r, from_revision=r["revision"] - 1,
                        state="blocked" if r["action"] == "block" else "bound") for r in primary["audit"]]
    require(audit["actions"] == expected_actions and audit["transitions"] == transitions
            and audit["routes"] == primary["routes"] and audit["operator_records"] == len(transitions)
            and audit["subjects_unchanged"] and audit["old_claims_conflict"]
            and set(audit["checkpoints"]) == {r["backup_ref"] for r in transitions},
            "Persisted route audit differs from the primary history")
    for row in transitions:
        saved = audit["checkpoints"][row["backup_ref"]]
        state = "bound" if row["action"] == "block" else "blocked"
        require(saved["files_match"] and saved["operator_records"] == (0 if state == "bound" else 2)
                and saved["routes"][row["route"]] == dict(owner=row["owner"], state=state,
                                                          revision=row["from_revision"]),
                "Route plan is not based on its own backup")
