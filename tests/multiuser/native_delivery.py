#!/usr/bin/env python3
"""Check a redacted native first-delivery trace offline. Never send or sign."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "preflight"))
import check
import evidence
import rehearse
from rehearsal_common import require_mock


def require(ok):
    if not ok:
        raise ValueError("inconsistent delivery trace")


def simulation():
    inv = check.read(check.HERE / "mock.json")
    result = rehearse.run()
    receipt = result["tasks"]["T16.1"]
    record = receipt["record"]
    return inv, {
        "schema_version": 1, "kind": "mock", "inventory_sha256": result["inventory_sha256"],
        "producer": dict(source_ref="SIM-Producer", event_ref=record["event_id"], mail_ref=record["mail_id"],
                         outbox_ref=record["outbox_id"], owner_ref=receipt["owner"],
                         body_sha256=receipt["copy_sha256"], ics_sha256=receipt["ics_sha256"]),
        "worker": dict(source_ref="SIM-Consumer", queue_ref=receipt["queue_ref"],
                       consumer_ref=receipt["consumer_ref"], outbox_ref=record["outbox_id"],
                       task_ref=record["task_id"], delivery_ref=record["delivery_id"],
                       lease_valid=True, authorized=True),
        "ledger": dict(source_ref="SIM-Ledger", delivery_ref=record["delivery_id"], task_ref=record["task_id"],
                       attempts=receipt["attempts"], revision=record["revision"],
                       state=record["state"], smtp_target_ref=receipt["smtp_target_ref"]),
        "receiver": dict(source_ref="SIM-Receiver", delivery_ref=record["delivery_id"], copy_ref=record["copy_id"],
                         owner_ref=result["reconciled"]["owner"], copies=receipt["copies"],
                         body_sha256=receipt["copy_sha256"],
                         ics_sha256=result["reconciled"]["ics_sha256"]),
        "projection": dict(source_ref="SIM-Writeback", mail_ref=record["mail_id"], delivery_ref=record["delivery_id"],
                           revision=receipt["projection_revision"], state=record["state"],
                           pending=receipt["projection_pending_after"]),
    }


def verify(inv, trace, *, mock=False, binary_sha256=None):
    if mock:
        require_mock(inv)
    else:
        require(evidence.target_inventory(inv)[0] == 0)
    if binary_sha256 is not None:
        require(binary_sha256 == inv["T17.0"]["candidate_sha256"])
    require(inv["T02.0"]["claim_policy"] == "explicit-history")
    topology = inv["T16.0"]
    template = check.read(HERE / "native_delivery.example.json")
    require(isinstance(trace, dict) and trace.keys() == template.keys())
    require(type(trace["schema_version"]) is int and trace["schema_version"] == 1)
    require(trace["kind"] == ("mock" if mock else "native_delivery"))
    require(trace["inventory_sha256"] == evidence.inventory_digest(inv))
    rows = []
    for name in ("producer", "worker", "ledger", "receiver", "projection"):
        row = trace[name]
        require(isinstance(row, dict) and row.keys() == template[name].keys())
        for key, value in row.items():
            if key.endswith(("_ref", "_sha256")):
                require(check.valid(key, value, mock))
        rows.append(row)
    p, w, ledger, r, projection = rows
    require(len({row["source_ref"] for row in rows}) == len(rows))
    require(len({p["event_ref"], p["mail_ref"], p["outbox_ref"], w["task_ref"],
                 w["delivery_ref"], r["copy_ref"]}) == 6)
    require(topology["delivery_mode"] == "native" and w["lease_valid"] is True and w["authorized"] is True)
    require(w["queue_ref"] == topology["queue_ref"] and w["consumer_ref"] == topology["consumer_ref"])
    require(ledger["smtp_target_ref"] == topology["smtp_target_ref"])
    require(p["outbox_ref"] == w["outbox_ref"] and p["mail_ref"] == projection["mail_ref"])
    require(w["task_ref"] == ledger["task_ref"])
    require(w["delivery_ref"] == ledger["delivery_ref"] == r["delivery_ref"] == projection["delivery_ref"])
    require(p["owner_ref"] == r["owner_ref"] == inv["T02.0"]["participant_b_ref"])
    require(p["body_sha256"] == r["body_sha256"] and p["ics_sha256"] == r["ics_sha256"])
    require(p["body_sha256"] != p["ics_sha256"])
    require(ledger["state"] == projection["state"] == "accepted" and projection["pending"] is False)
    require(all(type(x) is int and x == 1 for x in (ledger["attempts"], r["copies"])))
    require(all(type(x) is int and x > 0 for x in (ledger["revision"], projection["revision"])))
    require(ledger["revision"] == projection["revision"])
    return dict(scope="offline_native_trace", kind=trace["kind"], attempts=1, copies=1,
                status="mock_consistent" if mock else "needs_human_review",
                projection_current=True, live_delivery=False, target_tested=False,
                release_approved=False, pilot_approved=False, public_gate="keep_closed")


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mock", action="store_true")
    mode.add_argument("--inventory", type=Path)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--binary-sha256")
    args = parser.parse_args(args)
    try:
        if args.mock:
            require(args.evidence is None and args.binary_sha256 is None)
            report = verify(*simulation(), mock=True)
        else:
            require(args.evidence is not None)
            report = verify(check.read(args.inventory), check.read(args.evidence), binary_sha256=args.binary_sha256)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Native trace rejected. Check the inventory and the five source records.", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
