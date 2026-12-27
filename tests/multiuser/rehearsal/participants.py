"""Independent SIM-01 participant expectations and actual per-subject views."""
from hashlib import sha256

import context19
from delivery_mock import COPY, ICS
from history_mock import A, B, COPIES
from participant_mock import ISOLATED, PARTICIPANTS, POLICY
from policy_matrix import ROUTES
from rehearsal_common import FIXTURE_SHA256, require_mock


FIRST_FIVE = set(COPIES) - {row[-1] for row in PARTICIPANTS.values()}
CHANGES = ("expired", "email_changed", "email_restored")


def _check(ok):
    if not ok:
        raise ValueError("Inconsistent SIM-01 participant evidence")


def _delivery(tasks, reference, live):
    receipt, recovery = tasks["T16.1"], tasks["T17.1"]
    record, receiver = receipt["record"], receipt["trace"]["receiver"]
    _check(receipt["owner"] == receiver["owner_ref"] == B
           and receipt["copies"] == receipt["attempts"] == receiver["copies"] == 1
           and record["delivery_id"] == receiver["delivery_ref"] == "SIM-Delivery-01"
           and record["copy_id"] == receiver["copy_ref"] == COPY
           and receipt["copy_sha256"] == receiver["body_sha256"] == reference["ownership"]["copies"][COPY]["sha256"]
           and receipt["ics_sha256"] == receiver["ics_sha256"] == recovery["backup"]["ics_sha256"]
           == sha256(ICS).hexdigest() and receipt["trace"]["inventory_sha256"] == FIXTURE_SHA256
           and all(recovery[key] is True for key in ("restored", "restart_matches", "rollback_matches")))
    if live:
        snap = recovery["snapshot"]
        _check(receipt["transport"] == "implicit_tls_loopback" and snap["same_ids"] is True
               and snap["upstream_matches"] is True and snap["visible"] == {A: 2, B: 2}
               and snap["cross_read_status"] == 404 and snap["delivery_ref"] == record["delivery_id"]
               and snap["attempts"] == snap["copies"] == 1 and snap["ics_sha256"] == receipt["ics_sha256"])
    else:
        _check(receipt["transport"] == "offline" and recovery["messages"] == len(COPIES)
               and recovery["tracked_copies"] == recovery["delivery_records"] == 1)


def _views(history, subject, live):
    stages = history["history"]["stages"] if live else history["policies"][POLICY]["stages"]
    result = {}
    final = "restart" if live else "reassigned_restart"
    for phase, key in (("before", "rotated"), ("after", "reassigned"), ("final", final)):
        stage = stages[key]
        owners = stage["owners"]
        _check(set(owners) == (set(COPIES) if phase == "final" else FIRST_FIVE)
               and sorted(k for k, owner in owners.items() if owner == "isolated") == ISOLATED)
        visible = sorted(label for label, owner in owners.items() if owner == subject)
        hidden = sorted(set(owners) - set(visible))
        if live:
            personal = history["access"][key][subject]
            _check(personal == dict(visible=visible, hidden=hidden) and stage["visible"][subject] == len(visible))
        else:
            _check(stage["visible"][subject] == visible)
        result["visible_" + phase] = visible
        result["hidden_" + phase] = hidden
    result["history_unchanged"] = (result["visible_before"] == result["visible_after"]
                                   and result["hidden_before"] == result["hidden_after"])
    return result


def _claims(auth, history, subject, original, current, channel, live):
    if live:
        audit, rotation = history["audit"], history["rotation"]
        _check(auth["routes"][original]["owner"] == subject and audit["routes"][current]["owner"] == subject
               and audit["routes"][current]["state"] == "bound" and audit["old_claims_conflict"] is True
               and rotation["independent_mock_proofs"] is True and history["hidden_status"] == 404
               and history["old_claims_reassigned"][subject] == dict(delivery_state="conflict", history_state="none")
               and history["current"][subject] == dict(delivery_state="bound",
                                                       history_state="retained" if subject == A else "none")
               and rotation["before_verification"][subject] == dict(delivery_state="verification_required",
                                                                    history_state="none"))
        change = auth["after_delivery"]
        _check(change["same_copy"] is True and change["routes"] == auth["routes"]
               and all(change["assertions"][event] == dict(delivery_state="verification_required",
                                                            history_state="none", visible=[COPY]) for event in CHANGES))
        return (history["old_claims_blocked"][subject]["delivery_state"],
                rotation["verified_before_edit"][subject]["delivery_state"])
    model = history["policies"][POLICY]
    _check(auth["assumed_channels"][subject] == channel and auth["verified_routes"][original] == subject
           and model["routes"][current]["owner"] == subject and model["routes"][current]["state"] == "bound"
           and all(auth["cases"][event]["delivery_state"] == "verification_required"
                   and auth["cases"][event]["visible"] == ["SIM-Existing-A"] for event in CHANGES))
    blocked = {row["route"] for row in model["audit"] if row["action"] == "block"}
    _check(original in blocked)
    return "conflict", "conflict" if current in blocked else "bound"


def _review(data, reference, tasks, live):
    require_mock(data)
    auth, history = tasks["T02.1"], tasks["T02.2"]
    cfg = data["T02.0"]
    _check(type(live) is bool and reference["inventory_sha256"] == FIXTURE_SHA256
           and reference["run_ref"] == data["common"]["run_ref"]
           and reference["decision"]["human_signatures"] == [] and reference["decision"]["target"] == "not_signed"
           and set(reference["participants"]) == set(PARTICIPANTS)
           and all(row["kind"] == "mock" and row["target_tested"] is False for row in (reference, auth, history))
           and history["public_gate"] == "keep_closed" and history["release_approved"] is False
           and history["pilot_approved"] is False and tasks["T16.1"]["target_tested"] is False
           and tasks["T16.1"]["live_delivery"] is False)
    if live:
        _check(history["claim_policy"] == POLICY and history["verified_new_addresses_match"] is True
               and history["original_restart_matches"] is True and history["recovery_matches"] is True
               and history["history"]["stable_ids"] is True)
    else:
        _check(history["configured_policy"] == auth["claim_policy"] == POLICY
               and history["policies"][POLICY]["comparison_only"] is False
               and history["inventory_sha256"] == FIXTURE_SHA256 and history["run_ref"] == reference["run_ref"])
    _delivery(tasks, reference, live)
    records = {}
    for subject, (role, original, current, rotation, first, last) in PARTICIPANTS.items():
        channel = cfg["channel_" + role.lower() + "_ref"]
        base = reference["participants"][subject]
        header = dict(kind="mock", record_ref="SIM-Participant-" + role, subject=subject, channel_ref=channel,
                      human_confirmed=False, run_ref=reference["run_ref"], policy=POLICY, matches=True)
        expected = dict(visible_before=[first], visible_after=[first], visible_final=[first, last],
                        hidden_final=sorted(set(COPIES) - {first, last}), blocked_claim="conflict",
                        rotation_state=rotation, old_login_invalidated=True, history_unchanged=True)
        _check(base == dict(header, original_address=original, current_address=current,
                            expected=expected, observed=expected) and base["human_confirmed"] is False
               and base["matches"] is True and base["observed"]["old_login_invalidated"] is True)
        expected.update(hidden_before=sorted(FIRST_FIVE - {first}), hidden_after=sorted(FIRST_FIVE - {first}))
        old, new = ROUTES[original], ROUTES[current]
        blocked, state = _claims(auth, history, subject, old, new, channel, live)
        observed = _views(history, subject, live)
        # Invalidating an upstream login is only modeled, including during a loopback run.
        observed.update(blocked_claim=blocked, rotation_state=state,
                        old_login_invalidated=base["observed"]["old_login_invalidated"])
        _check(expected == observed)
        records[subject] = dict(header, task="T02.3", source="loopback" if live else "offline",
                                original_route=old, current_route=new, target_tested=False,
                                expected=expected, observed=observed)
    return records


def review(data, reference, tasks, *, live=False):
    """Return the two records together or fail without echoing an individual record."""
    try:
        return _review(data, reference, tasks, live)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        raise ValueError("Invalid SIM-01 participant review") from None
