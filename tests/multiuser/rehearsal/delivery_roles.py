"""T16.4. Three synthetic readers of one delivery record. No signing or switch path."""
from copy import deepcopy
import re

import context19
from rehearsal_common import FIXTURE_SHA256, require_mock
import scope_review
import signoff


# Parsed SIM-01 preflight delivery_review.run(), including the isolated F13 hold.
REFERENCE_SHA256 = "56bafdede77fe480269cb44d0d65b7095eb62f0d24b3ddf950164db1db9de3ac"


def _check(condition):
    if not condition:
        raise ValueError("Invalid SIM-01 delivery role review")


def _duty(data, monitor):
    """Keep the notification platform and the independent reconciler separate."""
    changes = ["phorge", "gorge", "routing", "queue", "lease", "ledger", "retry_policy"]
    return dict(
        stop_owner_ref=data["T17.0"]["stop_owner_ref"],
        pause_creation_and_claims=monitor["queue_lease_projection"],
        preserve_ledger_and_check_receipts=monitor["copies_and_unknown"],
        review_notification_need=monitor["business"], independent_review=data["common"]["reviewer_ref"],
        stop_on=["cross_mailbox", "unauthorized_recipient", "unexpected_egress", "unexplained_loss",
                 "duplicate", "unexpected_resend", "unresolved_delivery", "inconsistent_recovery"],
        recheck_on_change=changes, retest=scope_review.retest_for(changes),
        resume_requires=["preserve_checkpoint_and_deltas", "reconcile_inflight_and_copies",
                         "clear_pending_writeback", "retest_affected_paths", "independent_review",
                         "new_business_and_operations_decision"],
        automatic_resume=False)


def _packet(data, reference, evidence_sha256):
    require_mock(data)
    _check(signoff._digest(reference) == REFERENCE_SHA256)
    _check(type(evidence_sha256) is str and re.fullmatch("[0-9a-f]{64}", evidence_sha256)
           and evidence_sha256 != "0" * 64)
    common, cfg = data["common"], data["T16.0"]
    monitor = dict(reference["monitor"])
    owners = dict(business=monitor["business"], operations=cfg["reconciliation_owner_ref"],
                  independent=common["reviewer_ref"])
    _check(monitor["copies_and_unknown"] == owners["operations"]
           and monitor["queue_lease_projection"] == cfg["delivery_owner_ref"]
           and len({*owners.values(), cfg["delivery_owner_ref"], data["T17.0"]["stop_owner_ref"]}) == 5)
    duty = _duty(data, monitor)
    notes = reference["dispositions"]
    # The archived business totals include both policies. Bind only the current
    # rehearsal policy here and use the caller's evidence digest for its results.
    facts = dict(
        business=dict(claim_policy=data["T02.0"]["claim_policy"],
                      dispositions={key: row["action"] for key, row in notes.items()}, resend_approved=False),
        operations=dict(unknown={key: row["disposition"] for key, row in notes.items()},
                        retained_native=sorted(reference["withdrawal"]["settled"]),
                        future_only=sorted(reference["withdrawal"]["future"]),
                        external_deliveries=reference["external_deliveries"]))
    shared = dict(kind="mock", task="T16.4", run_ref=common["run_ref"], environment_ref=common["environment_ref"],
                  config_ref=common["config_ref"], mode=cfg["delivery_mode"], versions_ref=cfg["versions_ref"],
                  inventory_sha256=FIXTURE_SHA256, reference_sha256=REFERENCE_SHA256,
                  evidence_sha256=evidence_sha256, duty_sha256=signoff._digest(duty),
                  target_tested=False, human_confirmed=False)
    records = {}
    for role, owner in owners.items():
        if role == "independent":
            facts[role] = dict(reviewed_sha256={k: signoff._digest(v) for k, v in records.items()},
                               unresolved=list(reference["unresolved"]), isolated=reference["quarantined_control"])
        records[role] = dict(shared, role=role, owner_ref=owner, record_ref="SIM-T16-" + role.capitalize(),
                             observations=facts[role])
    control = dict(delivery_id=reference["quarantined_control"], disposition="unresolved", isolated=True,
                   blocked=True, action="isolate_and_block", records={}, resend_approved=False)
    return dict(shared, records=records, monitor=monitor, duty=duty, control=control, simulation="reconciled",
                human_signatures=[], target="not_signed", pilot_approved=False, release_approved=False,
                live_switch=False, public_gate="keep_closed")


def _controls():
    return (
        ("missing_business", lambda p: p["records"].pop("business")),
        ("missing_operations", lambda p: p["records"].pop("operations")),
        ("missing_independent", lambda p: p["records"].pop("independent")),
        ("conflicting_reviewer", lambda p: p["records"]["independent"].update(owner_ref="SIM-Operations")),
        ("reused_record", lambda p: p["records"]["business"].update(record_ref="SIM-T16-Operations")),
        ("other_evidence", lambda p: p["records"]["operations"].update(evidence_sha256=signoff._digest(p))),
        ("missing_duty", lambda p: p["duty"].pop("stop_owner_ref")),
        ("automatic_resume", lambda p: p["duty"].update(automatic_resume=True)),
        ("resend", lambda p: p["records"]["business"]["observations"].update(resend_approved=True)),
        ("unresolved_main", lambda p: p["records"]["independent"]["observations"]["unresolved"].append(
            "SIM-F07-Delivery")),
        ("review_for_isolated_control", lambda p: p["control"].update(records=deepcopy(p["records"]))),
        ("human_claim", lambda p: p["records"]["business"].update(human_confirmed=True)),
    )


def verify(data, reference, evidence_sha256, result):
    """Rebuild from trusted inputs, including both records cited by the independent reader."""
    try:
        expected = _packet(data, reference, evidence_sha256)
        expected["blocked_checks"] = [name for name, _ in _controls()]
        # Canonical JSON also distinguishes False from 0 and ignores object order.
        _check(result == expected and signoff._digest(result) == signoff._digest(expected))
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, IndexError):
        raise ValueError("Invalid SIM-01 delivery role review") from None


def rehearse(data, reference, evidence_sha256):
    """Reject each altered copy through the same verifier used for the complete review."""
    result = _packet(data, reference, evidence_sha256)
    controls = _controls()
    result["blocked_checks"] = [name for name, _ in controls]
    verify(data, reference, evidence_sha256, result)
    for _, change in controls:
        altered = deepcopy(result)
        change(altered)
        try:
            verify(data, reference, evidence_sha256, altered)
        except ValueError:
            continue
        raise ValueError("Altered SIM-01 delivery role review accepted")
    return result
