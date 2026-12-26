"""T16.4. Review delivery evidence and rehearse a future-only producer switch."""
from collections import Counter
from hashlib import sha256
import json
import sys

import check
import dispatch
from dispatch import require
from rehearsal_common import require_mock


def _withdraw(cases):
    """Pause intake at four real checkpoints in the mock traces, then drain by owner."""
    cut = {"lease_takeover": "prepared", "stale_submission": "worker_stopped",
           "data_lost_received": "data_reply_lost", "writeback_interrupted": "php_unavailable"}
    held = {}
    for scenario, event in cut.items():
        item = cases[scenario]
        point = next((p for p in item["timeline"] if p["event"] == event), None)
        require(point and not point["archived"], "No checkpoint before recovery")
        held[item["delivery_id"]] = dict(owner="native", digest=item["snapshot_sha256"],
                                         state=point["state"], pending=point["projection_pending"])
    require(Counter(r["state"] for r in held.values()) == Counter(["prepared", "submitting", "unknown", "accepted"])
            and sum(r["pending"] for r in held.values() if r["state"] == "accepted") == 1,
            "Incomplete in-flight inventory")
    owners = {key: r["owner"] for key, r in held.items()}
    producer = None

    def publish(delivery_id):
        if producer is None:
            return "paused"
        # The original owner is immutable even when a duplicate wakeup arrives.
        return owners.setdefault(delivery_id, producer)

    new_id = "SIM-Future-Legacy"
    require(publish(new_id) == "paused" and new_id not in owners, "Intake did not pause")
    producer = "legacy"
    require(publish(new_id) == "legacy", "Future work was not separated")
    settled = {}
    for scenario in cut:
        item = cases[scenario]
        key = item["delivery_id"]
        require(publish(key) == "native" and held[key]["digest"] == item["snapshot_sha256"]
                and item["archived"] and not item["projection_pending"] and not item["blocked"],
                "Cannot drain prior native work")
        settled[key] = dict(owner=owners[key], state=item["state"], disposition=item["disposition"],
                            attempts=item["attempts"], copies=item["copies"])
    return dict(paused=True, inventory=held, settled=settled, future={new_id: owners[new_id]},
                migrated_existing=0, live_switch=False, keep_native_consumer_and_ledger=True)


def review(data, report):
    require_mock(data)
    tasks = report["tasks"]
    business, faults = tasks["T16.2"], tasks["T16.3"]
    require(report["task"] == "T16.2–T16.3" and report["environment_ref"] == data["common"]["environment_ref"]
            and report["kind"] == "mock" and report["run_ref"] == data["common"]["run_ref"]
            and report["inventory_sha256"] == business["inventory_sha256"]
            and report["target_tested"] is False and report["release_approved"] is False
            and report["live_delivery"] is False and report["public_gate"] == "keep_closed",
            "Wrong delivery review scope")
    outcomes = dispatch.reconcile(data, business, faults)
    require(outcomes == report["fault_outcomes"] == dict(accepted=5, failed=3, cancelled=1, unknown=3),
            "Unexpected fault outcomes")
    reviews = {}
    for item in faults["cases"].values():
        if item["state"] != "unknown":
            continue
        record = item["manual_review"]
        action = "no_resend" if item["copies"] else "separate_approval_new_linked_id"
        require(record and record["action"] == action and record["delivery_id"] == item["delivery_id"]
                and record["disposition"] == item["disposition"] and record["human_confirmed"] is False
                and record["operations_ref"] == faults["reconciliation_owner_ref"]
                and record["business_ref"] == "SIM-Business" and record["resend_approved"] is False,
                "Missing independent disposition")
        reviews[item["delivery_id"]] = record
    negative = faults["unresolved_control"]
    require(negative["manual_review"]["action"] == "isolate_and_block"
            and negative["manual_review"]["resend_approved"] is False, "Missing hold")
    cfg = data["T16.0"]
    return dict(task="T16.4", kind="mock", run_ref=report["run_ref"], simulation="reconciled",
                inventory_sha256=report["inventory_sha256"], target_tested=False, release_approved=False,
                target="not_signed", human_signatures=[], public_gate="keep_closed", mode=cfg["delivery_mode"],
                versions_ref=cfg["versions_ref"], target_source_verified=False,
                monitor=dict(queue_lease_projection=cfg["delivery_owner_ref"],
                             copies_and_unknown=cfg["reconciliation_owner_ref"], business="SIM-Business"),
                business=business["totals"], fault_outcomes=outcomes, dispositions=reviews,
                unresolved=[], quarantined_control=negative["delivery_id"], external_deliveries=0,
                withdrawal=_withdraw(faults["cases"]),
                source_sha256=sha256(json.dumps(report, sort_keys=True).encode()).hexdigest())


def run():
    data = check.read(check.HERE / "mock.json")
    require_mock(data)
    return review(data, dispatch.run())


if __name__ == "__main__":
    sys.exit(dispatch.cli(sys.argv[1:], run))
