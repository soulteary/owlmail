"""Two fictional participant reviews of the explicit-history replay. No signatures."""
import history
import orchard
from history_mock import A, B, COPIES, NEW, ORIGINAL, OTHER
from rehearsal_common import FIXTURE_SHA256, require_mock


POLICY = "explicit-history"
# The two expected views come from the scenario, never from the recovered owner map.
PARTICIPANTS = {
    A: ("A", ORIGINAL, NEW, "bound", "SIM-Copy-A-01", "SIM-Copy-A-02"),
    B: ("B", OTHER, ORIGINAL, "conflict", "SIM-Copy-B-01", "SIM-Copy-B-02"),
}
ISOLATED = ["SIM-Past-A", "SIM-Past-A2", "SIM-Past-B"]


def _require(condition):
    if not condition:
        raise ValueError("SIM-01 participant mismatch")


def _records(data, replay):
    require_mock(data)
    cfg, common = data["T02.0"], data["common"]
    _require(cfg["stable_nonreused_id"] is True and cfg["independent_control"] is True
             and (cfg["participant_a_ref"], cfg["participant_b_ref"]) == (A, B)
             and len({cfg["channel_a_ref"], cfg["channel_b_ref"], common["inbox_ref"]}) == 3)
    _require(replay["kind"] == "mock" and replay["task"] == "T02.2" and replay["inventory_sha256"] == FIXTURE_SHA256
             and replay["run_ref"] == common["run_ref"] and replay["environment_ref"] == common["environment_ref"]
             and replay["release_approved"] is False and replay["target_tested"] is False
             and replay["public_gate"] == "keep_closed" and replay["configured_policy"] == POLICY
             and replay["comparison_only"] == "verified-email" and set(replay["policies"]) == {POLICY, "verified-email"})
    report = replay["policies"][POLICY]
    history._verify(report, orchard.rehearsal_state(data), POLICY)
    _require(report["policy"] == POLICY and report["subjects"] == [A, B]
             and all(event["namespace"] == cfg["namespace_ref"] for event in report["audit"])
             and report["old_logins_invalidated"] is True and report["stale_recipient_rejected"] is True
             and report["conflict_before_reassignment"] is True
             and report["unowned"] == dict(isolated=ISOLATED, pending=[]))
    first, second = report["backups"]
    _require(first["history_unchanged"] is True and second["history_unchanged"] is True
             and second["after"] == report["routes"] and second["before"][NEW] == report["routes"][NEW])
    stages = {row["stage"]: row["owners"] for row in report["stages"]}
    records = {}
    for subject, (role, original, current, rotation, old_id, new_id) in PARTICIPANTS.items():
        channel = cfg["channel_" + role.lower() + "_ref"]
        initial, final = first["before"][original], report["routes"][current]
        _require(initial["owner"] == first["after"][original]["owner"] == final["owner"] == subject
                 and initial["state"] == final["state"] == "bound"
                 and first["after"][original]["state"] == "blocked"
                 and first["after"][original] == second["before"][original])
        expected = dict(visible_before=[old_id], visible_after=[old_id], visible_final=[old_id, new_id],
                        hidden_final=sorted(set(COPIES) - {old_id, new_id}), blocked_claim="conflict",
                        rotation_state=rotation, old_login_invalidated=True, history_unchanged=True)
        state = second["before"][current]["state"]
        views = {phase: sorted(key for key, owner in stages[phase].items() if owner == subject)
                 for phase in ("rotated", "reassigned", "reassigned_restart")}
        observed = dict(visible_before=views["rotated"], visible_after=views["reassigned"],
                        visible_final=views["reassigned_restart"],
                        hidden_final=sorted(k for k, msg in report["messages"].items() if msg["owner"] != subject),
                        blocked_claim=report["blocked_claims"][original],
                        rotation_state="conflict" if state == "blocked" else state,
                        old_login_invalidated=report["old_logins_invalidated"],
                        history_unchanged=views["rotated"] == views["reassigned"])
        _require(expected == observed)
        records[subject] = dict(kind="mock", human_confirmed=False, record_ref="SIM-Participant-" + role,
                                subject=subject, channel_ref=channel, original_address=original,
                                current_address=current, policy=POLICY, run_ref=common["run_ref"],
                                expected=expected, observed=observed, matches=True)
    return records


def review(data, replay):
    """Return both masked records together or reject the entire input without echoing it."""
    try:
        return _records(data, replay)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, RecursionError):
        raise ValueError("Invalid SIM-01 participant evidence") from None
