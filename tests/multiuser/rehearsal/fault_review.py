"""T16.3. Reconcile the original SIM-01 ledger with separately observed copies."""
from collections import Counter
from hashlib import sha256

import context19
import delivery_mock
from rehearsal_common import FIXTURE_SHA256, require_mock
import signoff


# Parsed T16.3 section of the original SIM-01 dispatch, including the negative control.
MODEL_SHA256 = "0e9cccd1e4234913542c20bef361b8f74cabcbcd09ad0c363139812a2115b28b"
MAIN = tuple(f"SIM-F{i:02}" for i in range(1, 13))
CONTROL = "SIM-F13"


def _check(ok):
    if not ok:
        raise ValueError("Inconsistent fault evidence")


def _decision(item, receipt, owner):
    """Reconstruct a separate operational record. Never rewrite an unknown attempt."""
    if item["state"] != "unknown":
        _check(item["manual_review"] is None and item["disposition"] is None)
        return None
    _check(receipt["attempts"] == 1 and item["attempt_log"][0]["outcome"] == "unknown")
    signal = receipt["receiver_evidence"]
    if signal == "stored" and receipt["copies"] == 1:
        disposition, action = "confirmed_received", "no_resend"
    elif signal == "rejected" and receipt["copies"] == 0:
        disposition, action = "confirmed_not_received", "separate_approval_new_linked_id"
    else:
        disposition, action = "unresolved", "isolate_and_block"
    decision = dict(delivery_id=receipt["delivery_id"], disposition=disposition, action=action,
                    operations_ref=owner, business_ref="SIM-Business", reviewed_at=item["timeline"][-1]["second"],
                    human_confirmed=False, resend_approved=False)
    _check(item["disposition"] == disposition and item["blocked"] is (disposition == "unresolved")
           and signoff._digest(decision) == signoff._digest(item["manual_review"]))
    return decision


def _receipt(item, observed):
    # Only a stored copy can supply body and attachment hashes. Compare exact
    # JSON types too, so true, 1.0 and 1 cannot stand in for one another.
    event = item["event_id"].encode("ascii")
    stored = item["receiver_evidence"] == "stored"
    calendar = delivery_mock.ICS.replace(b"SIM-Event-01", event)
    expected = dict(delivery_id=item["delivery_id"], attempts=len(item["attempt_log"]),
                    receiver_evidence=item["receiver_evidence"], copies=len(item["copy_ids"]),
                    copy_ids=item["copy_ids"], body_sha256=sha256(event).hexdigest() if stored else None,
                    ics_sha256=sha256(calendar).hexdigest() if stored else None)
    _check(type(observed) is dict and type(observed["copy_ids"]) is list
           and signoff._digest(observed) == signoff._digest(expected))


def _review(data, raw, evidence):
    require_mock(data)
    _check(signoff._digest(raw) == MODEL_SHA256 and type(evidence) is dict and set(evidence) == {*MAIN, CONTROL})
    cfg = data["T16.0"]
    owner = cfg["reconciliation_owner_ref"]
    cases = {row["case_id"]: row for row in raw["cases"].values()}
    negative = raw["unresolved_control"]
    _check(set(cases) == set(MAIN) and negative["case_id"] == CONTROL
           and negative["isolated"] is True and negative["blocked"] is True)
    alerts, dispositions = {}, {}
    outcomes = Counter()
    differences = dict(unexplained_losses=0, duplicate_copies=0, external_deliveries=0,
                       unexpected_resends=0, unreconciled=0)
    for key in MAIN:
        row, observation = cases[key], evidence[key]
        _receipt(row, observation)
        outcomes[row["state"]] += 1
        alerts[key] = list(row["alerts"])
        decision = _decision(row, observation, owner)
        if decision:
            dispositions[key] = decision
            differences["unreconciled"] += int(decision["disposition"] == "unresolved")
        expected_copy = row["state"] == "accepted" or row["disposition"] == "confirmed_received"
        differences["unexplained_losses"] += max(0, int(expected_copy) - observation["copies"])
        differences["duplicate_copies"] += max(0, observation["copies"] - int(expected_copy))
        log = row["attempt_log"]
        differences["external_deliveries"] += sum(a["target"] != cfg["smtp_target_ref"] for a in log)
        differences["unexpected_resends"] += sum(
            a["outcome"] != "retry_wait" or b["started"] < a["finished"] + raw["retry_seconds"]
            for a, b in zip(log, log[1:]))
    _check(not any(differences.values()) and set(dispositions) == {"SIM-F06", "SIM-F07", "SIM-F08"})
    main = dict(cases=len(cases), attempts=sum(evidence[k]["attempts"] for k in MAIN),
                copies=sum(evidence[k]["copies"] for k in MAIN), outcomes=dict(outcomes), differences=differences,
                alerts=alerts, dispositions=dispositions)

    # F13 cannot be counted as a fourth reconciled unknown or treated as a rejection.
    control = evidence[CONTROL]
    _receipt(negative, control)
    hold = _decision(negative, control, owner)
    _check(hold and hold["action"] == "isolate_and_block" and control["receiver_evidence"] is None)
    quarantine = dict(case_id=CONTROL, delivery_id=control["delivery_id"], state=negative["state"],
                      attempts=control["attempts"], copies=control["copies"], receiver_evidence=None,
                      alerts=list(negative["alerts"]), manual_review=hold, isolated=True, blocked=True)
    return dict(kind="mock", task="T16.3", run_ref=raw["run_ref"], inventory_sha256=FIXTURE_SHA256,
                model_sha256=MODEL_SHA256, evidence_sha256=signoff._digest(evidence), main=main,
                control=quarantine, target_tested=False, pilot_approved=False, release_approved=False,
                human_signatures=[], public_gate="keep_closed")


def review(data, raw, evidence):
    """Require the complete fixed exercise. On mismatch return no partial report."""
    try:
        return _review(data, raw, evidence)
    except (ValueError, KeyError, TypeError, IndexError, RecursionError, AttributeError):
        raise ValueError("Invalid SIM-01 fault review") from None
