#!/usr/bin/env python3
"""Rehearse SIM-01 offline or additionally run the pinned local review pair."""
import json
import os
from pathlib import Path
import sys

import context19
import business
import cold_checkpoint
import cross_review
import delivery
import delivery_decision
import delivery_review
import faults
import freeze
from delivery_mock import COPY
import identity
from lab import require
import loopback
import maintainer
import native_delivery
import policy_matrix
import reassignment
import recovery
import review_decision
import rehearse
from rehearsal_common import FIXTURE_SHA256
import signoff


def reconcile(reference, auth, receipt, backup):
    baseline = rehearse.run()["tasks"]
    require(all(receipt[key] == value for key, value in baseline["T16.1"].items())
            and backup == baseline["T17.1"] and backup["delivery_records"] == 1,
            "Delivery or restore differs from SIM-01")
    copies = reference["ownership"]["copies"]
    sample = copies[COPY]
    owner = auth["verified_routes"]["SIM-Route-B"]
    require(reference["inventory_sha256"] == FIXTURE_SHA256 and reference["run_ref"] == "SIM-01"
            and reference["ownership"]["policy"] == auth["claim_policy"] == "explicit-history"
            and owner == receipt["owner"] == sample["before"] == sample["after"] == sample["reopened"] == "SIM-B"
            and sample["sha256"] == receipt["copy_sha256"] and receipt["record"]["copy_id"] == COPY
            and receipt["trace"] == native_delivery.simulation()[1]
            and receipt["ics_sha256"] == backup["backup"]["ics_sha256"]
            and backup["messages"] == len(copies) == 7
            and backup["tracked_copies"] == receipt["attempts"] == receipt["copies"] == 1
            and backup["restored"] and backup["restart_matches"] and backup["rollback_matches"]
            and backup["timing_measured"] is False, "Inconsistent SIM-01 observations")


def run(candidate=None, gated=None, *, browser=False):
    require(type(browser) is bool and (not browser or candidate is not None), "Browser needs both programs")
    require((candidate is None) == (gated is None), "Supply both programs")
    data = context19.load()
    reference = signoff.run()
    auth = identity.offline(data)
    receipt = delivery.offline(data)
    backup = recovery.offline(data)
    reconcile(reference, auth, receipt, backup)
    matrix = policy_matrix.offline(data)
    selected = reassignment.primary(matrix, reference["ownership"], auth, receipt)
    result = dict(schema_version=1, kind="mock", run_ref=reference["run_ref"],
                  environment_ref=reference["environment_ref"], inventory_sha256=FIXTURE_SHA256,
                  claim_policy=auth["claim_policy"], target_tested=False, release_approved=False,
                  pilot_approved=False, public_gate="keep_closed",
                  offline={"T02.1": auth, "T02.2": matrix, "T16.1": receipt, "T17.1": backup})
    result["offline"]["T02.3"] = review_decision.review(data, reference, result["offline"])
    result["offline"]["T16.2"] = business.offline(data, result["offline"])
    result["offline"]["T16.3"] = faults.offline(data, result["offline"])
    delivery_reference = delivery_review.run()
    result["offline"]["T16.4"] = delivery_decision.review(data, delivery_reference, result["offline"])
    result["offline"]["T17.2"] = freeze.offline(data, result["offline"])
    result["offline"]["T17.3"] = cold_checkpoint.offline(data, result["offline"])
    result["offline"]["T17.4"] = cross_review.review(
        data, result["offline"], identity_reference=reference, delivery_reference=delivery_reference)
    if candidate is not None:
        result["loopback"] = loopback.run(candidate, gated, reference["ownership"], receipt, selected)
        review = review_decision.review(data, reference, result["loopback"], live=True)
        review_decision.compare(result["offline"]["T02.3"], review)
        result["loopback"]["T02.3"] = review
        result["loopback"]["T16.2"] = business.live(candidate, gated, data, result["offline"],
                                                    result["loopback"], browser=browser)
        result["loopback"]["T16.3"] = faults.live(candidate, gated, data, result["offline"], result["loopback"])
        result["loopback"]["T16.4"] = delivery_decision.review(data, delivery_reference, result["offline"],
                                                               result["loopback"])
        result["loopback"]["T17.2"] = freeze.live(candidate, gated, data, delivery_reference,
                                                   result["offline"], result["loopback"])
        result["loopback"]["T17.3"] = cold_checkpoint.live(
            candidate, gated, data, delivery_reference, result["offline"], result["loopback"],
            reference["ownership"], selected)
        result["loopback"]["T17.4"] = cross_review.review(
            data, result["offline"], result["loopback"], identity_reference=reference,
            delivery_reference=delivery_reference)
    # Finish all T17.4 checks before adding either downstream decision.
    refs = dict(identity_reference=reference, delivery_reference=delivery_reference)
    result["offline"]["T17.5"] = maintainer.review(data, result["offline"], **refs)
    if candidate is not None:
        result["loopback"]["T17.5"] = maintainer.review(data, result["offline"], result["loopback"], **refs)
    return result


def main(args):
    browser = len(args) == 5 and args[-1] == "--browser"
    if browser:
        args = args[:-1]
    if args and (len(args) != 4 or set(args[::2]) != {"--candidate", "--gated"} or not all(args[1::2])
                 or any(value.startswith("--") for value in args[1::2])):
        print("Usage: run.py [--candidate LOCAL_REVIEW --gated LOCAL_CONTROL [--browser]]", file=sys.stderr)
        return 2
    try:
        options = {key[2:]: Path(value) for key, value in zip(args[::2], args[1::2])}
        output = json.dumps(run(**options, browser=browser), sort_keys=True, indent=2)
    except cross_review.ReturnTo as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception:
        # Never echo private paths, raw mail, account material or subprocess output.
        print("SIM-01 rehearsal failed. Check the fixtures, pinned builds and lab prerequisites.", file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main(sys.argv[1:]))
