"""T17.4. Join independent SIM-01 delivery, receiver, withdrawal and recovery records."""
from collections import Counter
from hashlib import sha256

import context19
import cold_delta
import delivery_decision
import delivery_review
from lab import require
from rehearsal_common import require_mock
from signoff import _digest


def _first(cfg, offline, tasks):
    row = tasks["T16.1"]
    job, trace = row["record"], row["trace"]
    ledger, worker, receiver, view = (trace[k] for k in ("ledger", "worker", "receiver", "projection"))
    require(cfg["delivery_mode"] == "native" and cfg["smtp_backend_count"] == 1
            and worker["queue_ref"] == row["queue_ref"] == cfg["queue_ref"]
            and worker["consumer_ref"] == row["consumer_ref"] == cfg["consumer_ref"]
            and ledger["smtp_target_ref"] == row["smtp_target_ref"] == cfg["smtp_target_ref"]
            and all(t["delivery_ref"] == job["delivery_id"] for t in (ledger, worker, receiver, view))
            and ledger["state"] == view["state"] == job["state"] == "accepted"
            and view["revision"] == ledger["revision"] == row["projection_revision"] == job["revision"] == 2
            and row["projection_pending_before"] is row["writeback_only"] is True
            and view["pending"] is row["projection_pending_after"] is False
            and ledger["attempts"] == receiver["copies"] == row["attempts"] == row["copies"] == 1,
            "SIM-01 queue or projection mismatch")
    historical = offline["T17.3"]["model"]
    point = historical["checkpoint"]
    archived = historical["recovery"]["copies"][job["copy_id"]]
    require(point["upstream_ref"] == cfg["phorge_db_ref"] == cfg["outbox_db_ref"] == cfg["mailer_db_ref"]
            and point["delivery_id"] == job["delivery_id"]
            and point["state_sha256"] == offline["T17.1"]["backup"]["restored_state_sha256"]
            and archived["owner"] == receiver["owner_ref"] == row["owner"]
            and archived["attachment_sha256"] == point["ics_sha256"] == row["ics_sha256"]
            == receiver["ics_sha256"] == tasks["T17.1"]["backup"]["ics_sha256"]
            and historical["freeze"]["in_flight"] == historical["freeze"]["unknown"] == 0,
            "Different stored notification or recovery point")


def _business(cfg, calendar):
    traces = calendar["traces"]
    rows = calendar["receipts"]
    require({r["delivery_id"] for r in rows} == set(traces)
            and len(traces) == len(rows) == len({r["copy_id"] for r in rows}) == 8
            and Counter(r["subject"] for r in rows) == {"SIM-A": 4, "SIM-B": 4},
            "Missing or duplicate business copy")
    for row in rows:
        trace = traces[row["delivery_id"]]
        require(all(trace[k] == cfg[k] for k in ("queue_ref", "consumer_ref", "smtp_target_ref"))
                and all(trace[k] == row[k] for k in ("task_id", "receipt_id", "copy_id", "attempt"))
                and trace["lease_valid"] is True and trace["state"] == row["state"] == "accepted"
                and trace["projection_pending"] is False and trace["projection_revision"] == row["revision"],
                "Business delivery does not match the receipt")


def _faults(cfg, faults, decision):
    cases, roles = faults["cases"], decision["roles"]
    records = roles["records"]
    unknown = {}
    for key, row in cases.items():
        receiver, recovered = faults["transport"][key], faults["recovery"][key]
        require(row["attempts"] == len(row["attempt_log"]) == receiver["attempts"] == recovered["attempts"]
                and row["copies"] == receiver["copies"] == len(receiver["copy_ids"]) == recovered["copies"]
                and row["projection_revision"] == row["revision"] == recovered["projection_revision"]
                and row["projection_pending"] is recovered["projection_pending"] is False
                and row["state"] == recovered["state"] and row["unexpected_resends"] == row["external_deliveries"] == 0
                and all(a["target"] == cfg["smtp_target_ref"] for a in row["attempt_log"]),
                "Attempt or receipt changed after ledger recovery")
        if row["state"] == "unknown":
            require(row["attempts"] == 1 and row["manual_review"]["resend_approved"] is False
                    and (receiver["receiver_evidence"], row["copies"], row["disposition"]) in (
                        ("stored", 1, "confirmed_received"), ("rejected", 0, "confirmed_not_received")),
                    "Unaccounted unknown result")
            unknown[row["delivery_id"]] = row["disposition"]
    attempts = sum(v["attempts"] for v in cases.values())
    copies = sum(v["copies"] for v in cases.values())
    require((len(cases), attempts, copies, len(unknown)) == (12, 14, 7, 3)
            and unknown == records["operations"]["observations"]["unknown"]
            and not records["independent"]["observations"]["unresolved"]
            and records["business"]["observations"]["resend_approved"] is False,
            "Delivery owners disagree with the main ledger")
    control, drill = roles["control"], decision["drill"]
    require(control["delivery_id"] == faults["unresolved_control"]["delivery_id"] == drill["control"]["delivery_id"]
            and control["delivery_id"] not in unknown and not control["records"]
            and faults["transport"]["SIM-F13"]["receiver_evidence"] is None
            and control["blocked"] is control["isolated"] is True and drill["control"]["switched"] is False
            and drill["withdrawal"]["migrated_existing"] == drill["resume"]["pending_after_drain"] == 0
            and drill["resume"]["future_only"] is True, "Isolated fault or withdrawal scope changed")
    return dict(fault_cases=len(cases), fault_attempts=attempts, fault_copies=copies,
                unknown_dispositions=unknown, isolated_control=control["delivery_id"])


def _loopback(cfg, storage, tasks, lab):
    first, snapshot = tasks["T16.1"], tasks["T17.1"]["snapshot"]
    expected = dict(unrelayed=0, unfinished=0, in_flight=0, accepted_pending=0, unknown=0, accepted=1, attempts=1,
                    blocked_writes=["producer", "relay", "enqueue", "claim", "submission"], queue_ref=cfg["queue_ref"],
                    delivery_ref=first["record"]["delivery_id"], projection_revision=first["projection_revision"])
    require(_digest(lab["inventory"]) == _digest(expected)
            and snapshot["delivery_ref"] == expected["delivery_ref"] and snapshot["projection_revision"] == 2
            and snapshot["ics_sha256"] == first["ics_sha256"] and snapshot["upstream_matches"] is True
            and snapshot["attempts"] == snapshot["copies"] == 1
            and all(_digest(lab[k]["snapshot"]) == _digest(snapshot) for k in ("recovery", "rollback")),
            "Recovered projection differs from the accepted notification")
    # Reconstruct the single, separate attempt. The accepted first delivery must stay settled.
    delta = lab["delta"]
    attempt = dict(copy_id=cold_delta.DELTA, delivery_id=cold_delta.DELIVERY, owner="SIM-B", revision=4,
                   route_ref="SIM-Route-A", queue_ref=cfg["queue_ref"], worker_ref=cfg["consumer_ref"], attempt=1,
                   target_ref=cfg["smtp_target_ref"], raw_sha256=sha256(cold_delta._message()).hexdigest(),
                   outcome="unknown", retry=False, reply_loss_simulated=True)
    require(delta["attempt_sha256"] == _digest(attempt) and delta["raw_sha256"] == attempt["raw_sha256"]
            and delta["ics_sha256"] == sha256(cold_delta.CALENDAR).hexdigest()
            and all(delta[k] == attempt[k] for k in ("copy_id", "delivery_id", "route_ref", "revision", "outcome"))
            and delta["recipient_ref"] == attempt["owner"] and delta["receiver_evidence"] == "stored"
            and delta["owner_ref"] == cfg["reconciliation_owner_ref"]
            and delta["storage_owner_ref"] == storage["storage_owner_ref"]
            and delta["user_available"] is delta["resend_approved"] is False
            and delta["missing_copies"] == delta["missing_attempts"] == 1,
            "Missing delta receipt, attempt or custodian")


def verify(data, offline, joint=None, *, reference=None):
    """Return only the agreed delivery facts. Do not approve a switch, import or resend."""
    require_mock(data)
    tasks = offline if joint is None else joint
    cfg, storage = data["T16.0"], data["T17.0"]
    decision, freeze, cold = (tasks[k] for k in ("T16.4", "T17.2", "T17.3"))
    roles = decision["roles"]
    reviewer = data["common"]["reviewer_ref"]
    require(roles["records"]["independent"]["owner_ref"] == reviewer == roles["duty"]["independent_review"]
            and roles["records"]["operations"]["owner_ref"] == cfg["reconciliation_owner_ref"]
            and roles["duty"]["stop_owner_ref"] == storage["stop_owner_ref"]
            and roles["duty"]["pause_creation_and_claims"] == cfg["delivery_owner_ref"],
            "Unexpected reconciliation owner")
    _first(cfg, offline, tasks)
    _business(cfg, tasks["T16.2"]["calendar"])
    summary = _faults(cfg, tasks["T16.3"], decision)
    if joint is not None:
        _loopback(cfg, storage, tasks, cold["lab"])
    delta = cold["model"]["rollback"] if joint is None else cold["lab"]["delta"]
    require(delta["outcome"] == "unknown" and delta["delta_attempts"] == delta["delta_copies"] == 1
            and delta["reconciled"] is True and delta["imported"] is False and delta["automatic_resends"] == 0
            and delta["disposition"] == "copy_preserved_offline"
            and offline["T17.3"]["model"]["missing"] == {"base_only": 1, "after_preservation": 0, "user_visible": 1},
            "Unsettled preservation or unexpected resend")
    if reference is None:
        reference = delivery_review.run()
    require(freeze["delivery_review_sha256"] == decision["review_sha256"]
            and all(cold["sources"][k] == freeze["sources"][k] == _digest(tasks[k])
                    for k in ("T16.1", "T16.2", "T16.3", "T16.4", "T17.1"))
            and cold["sources"]["T17.2"] == _digest(freeze) and cold["freeze_sha256"] == freeze["record_sha256"]
            and _digest(delivery_decision.review(data, reference, offline, joint)) == _digest(decision),
            "Different delivery review or checkpoint")
    return dict(reviewer_ref=reviewer, queue_ref=cfg["queue_ref"], consumer_ref=cfg["consumer_ref"],
                smtp_target_ref=cfg["smtp_target_ref"], delivery_ref=tasks["T16.1"]["record"]["delivery_id"],
                projection_revision=tasks["T16.1"]["projection_revision"], business_notifications=8,
                delta_owner_ref=cfg["reconciliation_owner_ref"], storage_owner_ref=storage["storage_owner_ref"],
                delta_outcome=delta["outcome"], automatic_resends=delta["automatic_resends"], user_missing=1,
                review_sha256=decision["review_sha256"], **summary)
