"""T17.5. Record the SIM-01 maintainer exercise. There is no approval input."""
from copy import deepcopy

import context19
import cross_review as qa
import decision_input
import decision_paths
import decision_stop
from lab import require
from rehearsal_common import FIXTURE_SHA256, require_mock
from signoff import _digest


# A simulated maintainer and deployment operator have no authority outside these examples.
OWNERS = {"candidate": "maintainer", "pilot": "maintainer", "release": "release", "deployment": "deployment"}
REASONS = ("no_target_signatures", "no_target_qa", "lab_builds_only", "no_target_recovery_validation",
           "delta_not_imported", "no_operational_authorization")


def _resolution(data, reviewed, paths, stop, duty_sha256):
    cfg = data["common"]
    roles, scope = paths["roles"], paths["scope"]
    require(roles["qa"] == reviewed["reviewer_ref"] == cfg["reviewer_ref"]
            and roles["release"] == data["T17.0"]["release_owner_ref"]
            and len(set(roles.values())) == len(roles) == 4
            and scope["participants"] == reviewed["subjects"] and scope["policy"] == reviewed["policy"]
            and scope["domain_ref"] == reviewed["domain_ref"] and paths["hypothetical"] is True,
            "Different SIM-01 actors or scope")
    require(stop["duty_sha256"] == duty_sha256 and stop["reconciliation_owner_ref"] == reviewed["delta_owner_ref"]
            and reviewed["automatic_resends"] == stop["automatic_resends"] == 0
            and stop["automatic_resume"] is False and stop["stop_owner_ref"] == data["T17.0"]["stop_owner_ref"],
            "Duty or stop conditions changed")
    require(reviewed["target"] == "not_signed" and reviewed["human_review"] is False
            and reviewed["human_signatures"] == [] and reviewed["target_rechecks"] == qa.RECHECK
            and reviewed["user_missing"] == 1 and reviewed["delta_outcome"] == "unknown"
            and reviewed["isolated_control"] == "SIM-F13-Delivery", "Incomplete decision context")
    # Four separate, empty scopes. A counterfactual path cannot populate any of them.
    records = {}
    for purpose, role in OWNERS.items():
        record = dict(purpose=purpose, owner_ref=roles[role], status="not_granted", scope=[],
                      review_sha256=reviewed["review_sha256"], human_signatures=[])
        records[purpose] = dict(record, record_sha256=_digest(record))
    return dict(choice="keep_closed", simulated_maintainer_ref=roles["maintainer"],
                reviewer_ref=roles["qa"], reasons=list(REASONS), authorization_records=records,
                target_signoffs={k: "not_signed" for k in ("T02", "T16", "T17")},
                target_rechecks=deepcopy(reviewed["target_rechecks"]), approved_policies=[],
                isolated_control=dict(delivery_id=reviewed["isolated_control"], action="isolate_and_block"),
                delta=dict(outcome="unknown", user_missing=1, imported=False, automatic_resends=0,
                           owner_ref=reviewed["delta_owner_ref"], storage_owner_ref=reviewed["storage_owner_ref"]),
                follow_up=dict(A01="await_explicit_approval", A02="await_explicit_approval"),
                stop_owner_ref=stop["stop_owner_ref"], validity="current_mock_evidence_only")


def review(data, offline, joint=None, *, identity_reference=None, delivery_reference=None):
    require_mock(data)
    reviewed = decision_input.verify(data, offline, joint, identity_reference=identity_reference,
                                     delivery_reference=delivery_reference)
    group = offline if joint is None else joint
    paths, stop = decision_paths.rehearse(data), decision_stop.rehearse(data)
    written = _resolution(data, reviewed, paths, stop, group["T16.4"]["roles"]["duty_sha256"])
    cfg = data["common"]
    row = dict(task="T17.5", batch=28, kind="mock", run_ref=cfg["run_ref"], environment_ref=cfg["environment_ref"],
               config_ref=cfg["config_ref"], inventory_sha256=FIXTURE_SHA256, default_mode="standalone",
               source=reviewed["source"], platform=reviewed["platform"], handoff=reviewed,
               review_sha256=reviewed["review_sha256"], evidence_sha256=reviewed["evidence_sha256"],
               written=written, hypothetical_paths=paths, stop=stop, simulation="rehearsal_only",
               candidate_approved=False, pilot_approved=False, release_approved=False, deployment_approved=False,
               public_release_approved=False, human_signatures=[], human_review=False, published=False,
               target_tested=False, target="not_signed", live_switch=False, service_resumed=False,
               ingress_reopened=False, resend_approved=False, import_approved=False, public_gate="keep_closed")
    qa._closed(row)
    return dict(row, decision_sha256=_digest(row))


def verify(data, offline, joint=None, **refs):
    """Reconstruct the complete record before accepting it in an offline packet."""
    group = offline if joint is None else joint
    expected = review(data, offline, joint, **refs)
    if _digest(group.get("T17.5")) != _digest(expected):
        raise qa.ReturnTo("T17.5")
    return expected
