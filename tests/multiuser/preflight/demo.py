"""Run only the bundled SIM-Orchard fixture and its negative controls."""
from copy import deepcopy
import json
import sys

import check
from orchard import simulate


# Each row changes one assumption in an otherwise complete inventory.
CASES = (
    ("shared_channel", "T02.0", "channel_b_ref", "SIM-BoxA", "channels"),
    ("recycled_id", "T02.0", "stable_nonreused_id", False, "stable_nonreused_id"),
    ("legacy_only", "T16.0", "delivery_mode", "legacy", "native_gap"),
    ("manual_worker", "T16.0", "automatic_consumption", False, "automatic_consumption"),
    ("missing_ledger", "T16.0", "persistent_ledger", False, "persistent_ledger"),
    ("split_database", "T16.0", "mailer_db_ref", "SIM-Other", "metamta"),
    ("fallback", "T16.0", "no_external_fallback", False, "no_external_fallback"),
    ("publishing_builder", "T17.0", "build_only", False, "build_only"),
    ("restore_over_source", "T17.0", "restore_target_ref", "SIM-Mail", "restore_overlap"),
)


def run():
    data = check.read(check.HERE / "mock.json")
    code, result = check.inspect(data)
    if code or result["status"] != "mock_consistent":
        raise ValueError("inconsistent mock")
    model = simulate(data)
    controls = {}
    for name, section, key, change, expected in CASES:
        altered = deepcopy(data)
        altered[section][key] = change
        rc, report = check.inspect(altered)
        if rc != 1 or report["blocked"] != [section + "." + expected] or report["missing"]:
            raise ValueError("unexpected negative control")
        controls[name] = report["blocked"][0]
    return {"inventory": result, "simulation": model, "blocked_controls": controls}


if __name__ == "__main__":
    try:
        if len(sys.argv) != 1:
            raise ValueError("no arguments accepted")
        print(json.dumps(run(), indent=2))
    except (OSError, ValueError, RecursionError):
        sys.exit("Mock failed. Use the unchanged bundled fixture with no arguments.")
