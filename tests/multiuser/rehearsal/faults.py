"""T16.3. Bind the committed sender ledger and independent receiver to the SIM-01 business run."""
import socket

import context19
import authority
import business
import delivery
import fault_inbox
import fault_ledger
import fault_review
import fault_transport
from lab import require
import lab
import loopback
from rehearsal_common import FIXTURE_SHA256, require_mock
import review_decision
import signoff


# Reviewed projections of the Batch 22 E series. Platform-specific review and
# optional browser evidence are checked separately from the common live rows.
BUSINESS = "740b09181fe7c2e44cb88a5e9bca9c691075981dd0025a7ccc1a5d03a3d03e66"
LOCAL = "2e3587d42c4351560c3a9abed91bdefa019709ebffbd994c2a81db668a13e06d"


def _inputs(data, offline, joint=None):
    require_mock(data)
    source = offline["T16.2"]
    review = offline["T02.3"]
    review_decision._check_record(review, "offline")
    require(signoff._digest(source) == BUSINESS
            and source["calendar"]["review_sha256"] == review["review_sha256"]
            and source["calendar"]["first_delivery_sha256"] == signoff._digest(offline["T16.1"]),
            "Recheck SIM-01 first delivery and business results")
    if joint is not None:
        review_decision.compare(review, joint["T02.3"])
        local = joint["T16.2"]
        require(signoff._digest(dict(local, browser=None, review_sha256=None)) == LOCAL
                and local["review_sha256"] == joint["T02.3"]["review_sha256"]
                and local["first_delivery_sha256"] == signoff._digest(joint["T16.1"])
                and joint["temporary_data_removed"] is True and local["temporary_data_removed"] is True
                and local["calendar"] == source["calendar"], "Incomplete T16.2 loopback result")
        business._reconcile(source, local["checkpoints"], local["personal"], local["browser"])
        source = local
    return dict(business_sha256=signoff._digest(source), calendar_sha256=signoff._digest(source["calendar"]),
                review_sha256=source["calendar"]["review_sha256"] if joint is None else source["review_sha256"])


def _evidence(transport, records):
    """A stored result needs actual bytes. An empty store supplies no rejection signal."""
    evidence = {}
    for case, row in transport.items():
        key = row["delivery_id"]
        receipt = records.get(key)
        signal = "stored" if receipt else None
        if row["signals"] == ["simulated_receiver_rejection_then_reply_loss"]:
            require(receipt is None and case == "SIM-F08", "Conflicting receiver decision")
            signal = "rejected"
        observed = dict(delivery_id=key, attempts=len(row["signals"]), receiver_evidence=signal,
                        copies=int(receipt is not None), copy_ids=[receipt["copy_id"]] if receipt else [],
                        body_sha256=receipt["body_sha256"] if receipt else None,
                        ics_sha256=receipt["ics_sha256"] if receipt else None)
        expected = {k: v for k, v in row.items() if k not in ("signals", "mode")}
        require(signoff._digest(observed) == signoff._digest(expected), "Fault receipt disagrees")
        evidence[case] = observed
    require(set(records) == {row["delivery_id"] for row in evidence.values() if row["copies"]},
            "Unattributed delivery")
    return evidence


def _exercise(data, sources, client=None, receiver=None):
    main = fault_transport.Transport(client)
    control = fault_transport.Transport()  # No process, no shared receiver, no possibility of a submission.
    live = client is not None

    def submit(case, attempt, key, body, calendar):
        if case == fault_review.CONTROL:
            control.submit(case, attempt, key, body, calendar)
        else:
            main.submit(case, attempt, key, body, calendar)
            if live:
                receiver.observe(client, main.receipts, case, attempt)

    raw, recovery = fault_ledger.exercise(data, submit)
    observations = main.observations()
    isolated = control.observations()
    require(set(observations) == set(fault_review.MAIN) and set(isolated) == {fault_review.CONTROL}
            and not control.receipts, "Mixed fault groups")
    observations.update(isolated)
    received = receiver.records if live else {k: fault_inbox.decode(k, v) for k, v in main.receipts.items()}
    evidence = _evidence(observations, received)
    review = fault_review.review(data, raw, evidence)
    cases = {}
    for name, item in list(raw["cases"].items()) + [("data_lost_unresolved", raw["unresolved_control"])]:
        case = item["case_id"]
        observed, log = observations[case], recovery[case]
        require(observed["attempts"] == log["attempts"] == len(log["handoffs"])
                and observed["copies"] == log["copies"] and observed["delivery_id"] == log["delivery_id"]
                and observed["mode"] == ("loopback" if live and case != fault_review.CONTROL else "offline")
                and log["timeline_sha256"] == signoff._digest(item["timeline"])
                and log["closed_store_verified"] and log["old_projection_ignored"],
                "Transport and recovered ledger disagree")
        if observed["copies"]:
            require(all(row["body_sha256"] == observed["body_sha256"] and row["ics_sha256"] == observed["ics_sha256"]
                        for row in log["handoffs"]), "Receipt differs from submitted event")
        # Preserve every tick and attempt, replacing the private address with a stable route label.
        cases[case] = dict({k: v for k, v in item.items() if k != "recipient"}, name=name,
                           route="outside_allowed_domain" if case == "SIM-F01" else "SIM-Route-A")
    negative = cases.pop(fault_review.CONTROL)
    clock = {k: raw[k] for k in ("clock", "lease_seconds", "retry_seconds", "stale_seconds",
                                 "observation_seconds", "max_attempts")}
    result = dict(kind="mock", task="T16.3", run_ref=raw["run_ref"], inventory_sha256=FIXTURE_SHA256,
                  source="loopback" if live else "offline", sources=sources, schedule=clock,
                  cases=cases, unresolved_control=negative, recovery=recovery, transport=observations,
                  review=review, receiver=None, target_tested=False, pilot_approved=False,
                  release_approved=False, public_gate="keep_closed")
    return result, main.receipts, main.connect_results


def offline(data, tasks):
    return _exercise(data, _inputs(data, tasks))[0]


def _check_attempts(result, expected, checkpoints):
    planned = []
    total = 0
    for case in (*fault_review.MAIN, fault_review.CONTROL):
        observed = result["transport"][case]
        entry = expected["transport"][case]
        mode = "offline" if case == fault_review.CONTROL else "loopback"
        require(signoff._digest(observed) == signoff._digest(dict(entry, mode=mode)), "Different fault signals")
        if case != fault_review.CONTROL:
            for index, signal in enumerate(entry["signals"], 1):
                added = int(signal.startswith("data_250"))
                total += added
                planned.append(dict(case_id=case, attempt=index, new_copies=added, total=total))
    require(signoff._digest(planned) == signoff._digest(checkpoints), "Wrong per-attempt receiver observations")


def live(candidate, gated, data, offline_tasks, joint):
    sources = _inputs(data, offline_tasks, joint)
    expected = offline_tasks["T16.3"]
    with loopback.programs(candidate, gated) as (scratch, target, pins):
        require(joint["platform"] == target and joint["sha256"] == pins, "Wrong notification programs")
        root = scratch / "faults"
        with socket.socket() as sock:
            sock.bind((lab.HOST, 0))
            port = sock.getsockname()[1]
        password = lab.prepare(root, **{"claim-policy": "explicit-history", "pending-cleanup-interval": "1h",
                                        "smtps-port": port})

        def start():
            require(authority.settings(root) == joint["settings_check"], "Different SIM-01 profile")
            return lab.running(scratch / "candidate", root, password, smtps_port=port)

        box = fault_inbox.Receiver()
        with start() as client:
            box.bind(client)
            result, wires, connections = _exercise(data, sources, client, box)
            system_status = business._smtp_only(client)
        box.stopped(root, wires)
        with start() as client:
            delivery.check_listener(client)
            box.observe(client, wires)
        box.stopped(root, wires)

    for field in ("schedule", "cases", "unresolved_control", "recovery", "review"):
        require(signoff._digest(result[field]) == signoff._digest(expected[field]), "Offline fault model changed")
    _check_attempts(result, expected, box.checkpoints)
    require(len(connections) == 2 and len(box.checkpoints) == result["review"]["main"]["attempts"] == 14
            and sum(row["new_copies"] for row in box.checkpoints) == len(wires) == 7,
            "Incomplete receiver observations")
    result["receiver"] = dict(connect_results=connections, checkpoints=box.checkpoints, receipts=box.records, smtp_only_status=system_status,
                              fresh_store=True, stopped_store_matches=True, restart_matches=True,
                              temporary_data_removed=True, control_connected=False)
    return result
