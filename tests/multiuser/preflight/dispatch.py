"""T16.2–3. Reconcile the two freshly generated SIM-01 exercises offline."""
from collections import Counter
import json
import sqlite3
import sys

import check
import faults_mock
import notifications_mock
import rehearse
from history_mock import A, B, NEW, ORIGINAL
from rehearsal_common import FIXTURE_SHA256, require_mock
from scope_mock import PRIMARY, COMPARISON


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _business(batch):
    routes = {NEW: A, ORIGINAL: B}
    require(batch["verified_routes"] == routes and batch["configured_policy"] == PRIMARY
            and batch["comparison_only"] == COMPARISON and set(batch["policies"]) == {PRIMARY, COMPARISON}
            and batch["totals"] == dict(events=12, notifications=16, ics=16, control_messages=2, control_copies=4),
            "Unexpected calendar scope")
    ids = set()
    for policy, row in batch["policies"].items():
        comparison = policy == COMPARISON
        events, receipts = row["events"], row["receipts"]
        require(row["policy"] == policy and row["comparison_only"] is comparison and row["reopened"]
                and len(events) == 6 and len(receipts) == 8 and len(row["control"]["copies"]) == 2
                and {(e["phase"], e["group"]) for e in events}
                == {(phase, group) for phase in ("pre", "post") for group in ("A", "B", "AB")},
                "Missing calendar event")
        for event in events:
            for key in (event["event_id"], event["publication_id"]):
                require(key and key not in ids, "Duplicate event")
                ids.add(key)
            targets = {"A": [A], "B": [B], "AB": [A, B]}[event["group"]]
            received = [r for r in receipts if r["event_id"] == event["event_id"]]
            require(sorted(event["audience"]) == sorted(r["subject"] for r in received) == targets
                    and sorted(event["delivery_ids"]) == sorted(r["delivery_id"] for r in received)
                    and all(r["phase"] == event["phase"] and r["group"] == event["group"] for r in received)
                    and len({r["ics_sha256"] for r in received}) == 1, "Calendar recipient mismatch")
        require(sorted(r["subject"] for r in row["control"]["copies"]) == [A, B], "Invalid To/Cc scope")
        manifest = {}
        for r in receipts + row["control"]["copies"]:
            require(routes.get(r["recipient"]) == r["subject"], "Stale notification mapping")
            keys = ["copy_id"]
            if "event_id" in r:
                keys.extend(("mail_id", "task_id", "outbox_id", "delivery_id", "receipt_id"))
                require((r["state"], r["attempt"], r["revision"]) == ("accepted", 1, 2)
                        and r["ics_filename"] == r["event_id"] + ".ics", "Incomplete delivery evidence")
            for field in keys:
                require(r[field] and r[field] not in ids, "Duplicate notification identifier")
                ids.add(r[field])
            deletion = r["subject"] == A and ("event_id" not in r or (r["phase"], r["group"]) == ("post", "AB"))
            require(r["deleted"] is deletion, "Unexpected deletion")
            if not deletion:
                isolated = r.get("phase") == "pre" and not comparison
                manifest[r["copy_id"]] = dict(owner=None if isolated else r["subject"], recipient=r["recipient"],
                                               copy_sha256=r["copy_sha256"], ics_sha256=r.get("ics_sha256"), read=False)
        n = 2 if comparison else 0
        stages = row["stages"]
        require(len(manifest) == 8 and manifest == row["manifest"] and row["retained"] == 4 - 2 * n
                and stages == dict(first_login={A: n, B: n}, post_login={A: n+2, B: n+2},
                                   with_control={A: n+3, B: n+3}, read={A: 1, B: 0}, final={A: n+1, B: n+3})
                and row["isolation"] == dict(foreign_status=404, missing_status=404, mixed_batch_status=404,
                                              foreign_cursor_status=400, batch_unchanged=True, run_scoped=True,
                                              other_copy_unchanged=True, zip_matches=True), "Personal view mismatch")
    return ids


def _faults(data, faults, ids):
    settings = data["T16.0"]
    require(set(faults["cases"]) == set(faults_mock.EXPECTED) and not faults["unreconciled"]
            and faults["system_account_read_status"] == 401 and faults["external_deliveries"] == 0
            and faults["reconciliation_owner_ref"] == settings["reconciliation_owner_ref"],
            "Incomplete fault matrix")
    require(faults["clock"] == "simulated" and
            (faults["lease_seconds"], faults["retry_seconds"], faults["stale_seconds"],
             faults["observation_seconds"], faults["max_attempts"]) == (15, 30, 120, 180, 2),
            "Unreviewed exercise timing")
    for name, row in faults["cases"].items():
        require(row["delivery_id"] not in ids and not row["blocked"] and not row["external_deliveries"]
                and row["archived"] and row["revision"] == row["projection_revision"]
                and not row["projection_pending"] and row["unexpected_resends"] == 0,
                "Outstanding delivery evidence")
        keys = [row[f] for f in ("case_id", "delivery_id", "mail_id", "outbox_id", "event_id", "task_id")]
        for key in keys + row["copy_ids"]:
            require(key and key not in ids, "Duplicate fault identifier")
            ids.add(key)
        log = row["attempt_log"]
        require((log and log[-1]["outcome"] == row["state"]) or (not log and row["state"] == "cancelled"),
                "Final attempt contradicts ledger")
        require(all(prev["outcome"] == "retry_wait" and nxt["started"] >= prev["finished"] + faults["retry_seconds"]
                    for prev, nxt in zip(log, log[1:])), "Unsupported retry")
        ticks = [step["second"] for step in row["timeline"]]
        require(ticks and ticks == sorted(ticks) and ticks[0] == 0, "Fault timeline out of order")
        require((row["state"], row["attempts"], row["copies"], row["disposition"]) == faults_mock.EXPECTED[name]
                and row["copies"] == len(row["copy_ids"]) and row["attempts"] == len(row["attempt_log"])
                and row["recipient"] == ("a@other.test" if name == "domain" else ORIGINAL)
                and all(a["delivery_id"] == row["delivery_id"] and a["target"] == settings["smtp_target_ref"]
                        and a["attempt"] == i for i, a in enumerate(row["attempt_log"], 1)),
                "Fault ledger mismatch")
        if row["state"] == "unknown":
            require(row["attempts"] == 1 and row["receiver_evidence"] == ("stored" if row["copies"] else "rejected"),
                    "Unexplained outcome")
        last = row["timeline"][-1]
        require(last["second"] >= faults["observation_seconds"]
                and all(last[k] == row[k] for k in ("state", "revision", "attempts", "copies")),
                "Incomplete observation window")
    negative = faults["unresolved_control"]
    require(negative["isolated"] and negative["blocked"] and not negative["external_deliveries"] and negative["state"] == "unknown" and negative["disposition"] == "unresolved"
            and negative["attempts"] == 1 and not negative["unexpected_resends"]
            and negative["delivery_id"] not in ids, "Unresolved case escaped quarantine")
    review = negative["manual_review"]
    log = negative["attempt_log"]
    require(len(log) == 1 and log[0]["outcome"] == "unknown" and log[0]["attempt"] == 1
            and log[0]["target"] == settings["smtp_target_ref"]
            and log[0]["delivery_id"] == review["delivery_id"] == negative["delivery_id"]
            and negative["receiver_evidence"] is None and negative["copies"] == 0 and not negative["copy_ids"]
            and review["disposition"] == "unresolved" and review["action"] == "isolate_and_block"
            and review["operations_ref"] == faults["reconciliation_owner_ref"]
            and review["business_ref"] == "SIM-Business" and review["human_confirmed"] is False
            and review["resend_approved"] is False and review["reviewed_at"] >= faults["observation_seconds"],
            "Invalid unresolved control")
    return dict(Counter(row["state"] for row in faults["cases"].values()))


def reconcile(data, batch, faults):
    require_mock(data)
    for row, task in ((batch, "T16.2"), (faults, "T16.3")):
        require(row["kind"] == "mock" and row["task"] == task and row["inventory_sha256"] == FIXTURE_SHA256
                and row["run_ref"] == data["common"]["run_ref"] and row["public_gate"] == "keep_closed"
                and all(row[k] is False for k in ("release_approved", "target_tested", "live_delivery")),
                "Incompatible evidence")
    return _faults(data, faults, _business(batch))


def run():
    data = check.read(check.HERE / "mock.json")
    require_mock(data)
    # T16.1 used the invitation-time addresses. Never replay that recipient mapping as current.
    initial = rehearse.run()["tasks"]["T16.1"]
    require(initial["owner"] == B and initial["attempts"] == initial["copies"] == 1
            and initial["smtp_target_ref"] == data["T16.0"]["smtp_target_ref"]
            and initial["writeback_only"] and not initial["projection_pending_after"], "Preflight drift")
    batch, faults = notifications_mock.run(data), faults_mock.run(data)
    outcomes = reconcile(data, batch, faults)
    return dict(task="T16.2–T16.3", kind="mock", run_ref=data["common"]["run_ref"],
                environment_ref=data["common"]["environment_ref"], inventory_sha256=FIXTURE_SHA256,
                public_gate="keep_closed", target_tested=False, release_approved=False, live_delivery=False,
                fault_outcomes=outcomes, preflight_delivery_id=initial["record"]["delivery_id"],
                tasks={"T16.2": batch, "T16.3": faults})


def cli(args, runner):
    if args:
        print("Use the fixed SIM-01 exercise without arguments.", file=sys.stderr)
        return 2
    try:
        result = json.dumps(runner(), sort_keys=True, indent=2)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
        print("SIM-01 evidence mismatch. Run the offline checks.", file=sys.stderr)
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:], run))
