"""T17.3. Replay the fixed recovery model and keep its scripted clock out of local measurements."""
from collections import Counter
from copy import deepcopy
import re

import context19
from history_mock import A, B
from policy_matrix import ROUTES
from rehearsal_common import require_mock
import restore_mock
from signoff import _digest


# Parsed tasks["T17.3"] in the original SIM-01 release review. Only physical
# SQLite sizes and the two derived file hashes are local to each replay.
MODEL_SHA256 = "32c7776f95eb6473a1bc64363151a1feaa05ab352ef8a9d055048a86c35d7647"
MARKS = ("pause", "inventory", "stopped", "checkpoint", "backup", "captured", "incident", "restore",
         "doctor", "first_start", "restart", "accepted", "rollback", "end")


def _check(ok):
    if not ok:
        raise ValueError("Inconsistent SIM-01 cold recovery")


def _missing():
    # This rehearsal has exactly one verified offline supplement, never imported.
    return dict(base_only=1, after_preservation=0, user_visible=1)


def measure(marks):
    """Compute elapsed lab times only after reconciling the fixed single-copy delta."""
    _check(type(marks) is dict and set(marks) == set(MARKS))
    _check(all(type(n) is int and 0 <= n < 2**63 for n in marks.values()))
    durations = {end: marks[end] - marks[start] for start, end in zip(MARKS, MARKS[1:])}
    _check(all(ns >= 0 for ns in durations.values())
           and marks["checkpoint"] < marks["captured"] and marks["incident"] < marks["accepted"])

    def elapsed(start, end):
        return (marks[end] - marks[start]) / 1_000_000

    timing = dict(intervals={k: ns / 1_000_000 for k, ns in durations.items()},
                  base_only_gap=elapsed("checkpoint", "incident"), preserved_gap=elapsed("captured", "incident"),
                  rto=elapsed("incident", "accepted"), freeze=elapsed("pause", "end"))
    return dict(clock="monotonic_ns", timing_measured=True, timing_ms=timing, missing=_missing(),
                imported=False, ingress_reopened=False, service_resumed=False, target_verified=False)


def _normalize(raw):
    result = deepcopy(raw)
    backup = result["backup"]
    size = backup.pop("bytes")
    archive = backup.pop("archive_sha256")
    manifest = backup.pop("manifest_sha256")
    _check(type(size) is int and size > 0 and archive != manifest
           and all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in (archive, manifest)))
    _check(_digest(result) == MODEL_SHA256)
    result["prior_evidence"].pop("source")
    return result


def _inventory(graph, initial):
    rows = graph["copies"]
    _check(initial == 12 and len(rows) == 11 and not set(graph["deleted"]).intersection(rows))
    _check(Counter(copy["role"] for copy in rows.values())
           == dict(personal=4, shared=2, retained=3, pending=1, deferred=1))
    routes = {ROUTES[address]: binding for address, binding in graph["routes"].items()}
    _check(routes == {"SIM-Route-A": [B, 4], "SIM-Route-B": ["blocked", 3], "SIM-Route-A2": [A, 2]})
    _check(rows["SIM-Shared-A"]["raw_sha256"] == rows["SIM-Shared-B"]["raw_sha256"])
    read = {}
    for person in (A, B):
        visible = sorted(k for k, copy in rows.items() if copy["owner"] == person)
        _check(visible == graph["visible"][person] and len(visible) == 3
               and graph["limits"][person] - len(visible) == graph["remaining"][person])
        read[person] = [k for k in visible if rows[k]["read"]]
    _check(read == {A: ["SIM-Shared-A"], B: ["SIM-Copy-B-01"]})
    # The wait and deferred samples carry no new participant routing rights.
    names = {**ROUTES, "wait@orchard.test": "SIM-Route-Wait", "held@orchard.test": "SIM-Route-Held"}
    for row in rows.values():
        row["route"] = names[row.pop("address")]
    return dict(graph, routes=routes, read=read, final_copies=len(rows))


def rehearse(data):
    """Use only the local preflight inventory and independent, disposable stores."""
    require_mock(data)
    try:
        record = _normalize(restore_mock.run(data))
        graph = _inventory(record["recovery"], record["backup"]["initial_copies"])
        timing, delta = record["timing"], record["rollback"]
        _check(timing["base_only_gap_seconds"] == timing["incident_seconds"] - timing["base_seconds"] == 60
               and timing["rpo_seconds"] == timing["incident_seconds"] - delta["captured_seconds"] == 0
               and timing["rto_seconds"] == timing["accepted_seconds"] - timing["incident_seconds"] == 720
               and timing["freeze_seconds"] == 960 <= timing["window_seconds"] == 1800)
        _check(delta["delta_copies"] == delta["delta_attempts"] == 1 and delta["outcome"] == "unknown"
               and delta["automatic_resends"] == 0 and delta["reconciled"] and not delta["imported"]
               and restore_mock.DELTA not in graph["copies"])
        return dict(record, recovery=graph, model_sha256=MODEL_SHA256, source="offline",
                    missing=_missing(), pilot_approved=False, service_resumed=False, target_verified=False)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
        raise ValueError("Invalid SIM-01 cold recovery model") from None
