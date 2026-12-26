"""Run the three linked SIM-01 checks locally. Never accept deployment input."""
import json
import sys

import check
import delivery_mock
import identity_mock
import orchard
import recovery_mock
from rehearsal_common import FIXTURE_SHA256, require_mock


def _join(reference, identity, delivery):
    """Carry the SQLite receipt into the seven-message checkpoint after reconciliation."""
    record = delivery["record"]
    key, copy_id = record["delivery_id"], record["copy_id"]
    message = reference["messages"].get(copy_id)
    if not message:
        raise ValueError("T16.1 returned an unexpected copy")
    owner = identity["verified_routes"].get(message["address"])
    if (delivery["kind"] != "mock" or reference["ledger"] != {key: record}
            or reference["projection"] != {key: delivery["projection_revision"]}
            or delivery["attempts"] != 1 or delivery["copies"] != 1
            or not delivery["projection_pending_before"] or delivery["projection_pending_after"]
            or not delivery["writeback_only"] or delivery["live_delivery"]
            or owner != delivery["owner"] or owner != message["owner"]
            or message["sha256"] != delivery["copy_sha256"]):
        raise ValueError("T16.1 receipt differs from the SIM-01 checkpoint")
    messages = dict(reference["messages"])
    messages[copy_id] = dict(message, owner=owner, sha256=delivery["copy_sha256"])
    return dict(reference, messages=messages, ledger={key: record},
                projection={key: delivery["projection_revision"]})


def run():
    data = check.read(check.HERE / "mock.json")
    require_mock(data)
    identity = identity_mock.run(data)
    if (identity["kind"] != "mock" or identity["claim_policy"] != data["T02.0"]["claim_policy"]
            or identity["namespace"] != data["T02.0"]["namespace_ref"] or identity["retained"] != 2):
        raise ValueError("T02.1 did not preserve the SIM-01 identity boundary")
    delivery, payload = delivery_mock.run(data, identity["verified_routes"])
    for field in ("queue_ref", "consumer_ref", "smtp_target_ref"):
        if delivery[field] != data["T16.0"][field]:
            raise ValueError("T16.1 receipt differs from the mock topology")
    state = _join(orchard.rehearsal_state(data), identity, delivery)
    expected = orchard.snapshot(state)[1].hex()
    recovery = recovery_mock.run(data, state, payload)
    backup = recovery["backup"]
    if (recovery["kind"] != "mock" or recovery["timing_measured"]
            or recovery["artifacts"]["product_built"] or recovery["artifacts"]["published"]
            or backup["restored_state_sha256"] != expected or backup["ics_sha256"] != delivery["ics_sha256"]
            or not all(backup[key] for key in ("permissions_match", "source_unchanged", "backup_unchanged"))
            or not recovery["restored"] or recovery["delivery_records"] != len(state["ledger"])
            or not recovery["restart_matches"] or not recovery["rollback_matches"]
            or recovery["messages"] != len(state["messages"])
            or recovery["tracked_copies"] != delivery["copies"]):
        raise ValueError("T17.1 recovery differs from the linked delivery")
    return {
        "kind": "mock", "scope": "SIM-Orchard rehearsal only",
        "environment_ref": data["common"]["environment_ref"], "run_ref": data["common"]["run_ref"],
        "config_ref": data["common"]["config_ref"], "inventory_sha256": FIXTURE_SHA256,
        "default_mode": "standalone", "public_gate": "keep_closed",
        "target_tested": False, "release_approved": False,
        "tasks": {"T02.1": identity, "T16.1": delivery, "T17.1": recovery},
        "reconciled": {"state_sha256": expected, "copy_id": delivery["record"]["copy_id"],
                       "ics_sha256": delivery["ics_sha256"], "owner": delivery["owner"]},
    }


def main(args):
    if args:
        print("The rehearsal accepts no arguments. Use the built-in SIM-01 mock.", file=sys.stderr)
        return 2
    try:
        result = run()
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print("SIM-01 rehearsal failed. Check the fixture and run the offline tests.", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
