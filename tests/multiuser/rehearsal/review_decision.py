"""Assemble a SIM-01 QA record from the current rehearsal. No target input or signing path."""
from copy import deepcopy

import context19
import authority
from lab import Failure, require
import loopback
import participants
from rehearsal_common import FIXTURE_SHA256, require_mock
import scope_review
import signoff


# Canonical projections of the batch 20 SIM-01 results. The same observation
# fields are stable on both local platforms. Build digests are checked separately.
STAGES = ("T02.1", "T02.2", "T16.1", "T17.1")
BASELINES = {
    "offline": "88e207ab70c08f81de8862311e184fecb63e6a07a74e551c473a2aaed6cff8c3",
    "loopback": "5508c9fa9e7d5e589d46abcee2d74b188a45a7d46c98615cfde7160f19aabd14",
}


def _sources(tasks, mode):
    rows = {stage: tasks[stage] for stage in STAGES}
    program = None
    if mode == "loopback":
        # Timing and aggregate backup size vary with the filesystem and
        # generated lab material. Retain both in T17.1, outside the baseline.
        recovery = deepcopy(rows["T17.1"])
        del recovery["timing_ms"], recovery["backup"]["bytes"]
        rows["T17.1"] = recovery
        history = rows["T02.2"]
        require(tasks["kind"] == "mock" and tasks["target_tested"] is False and tasks["release_approved"] is False
                and tasks["sha256"] == loopback.hashes(tasks["platform"])
                and tasks["gated_refused"] is True and tasks["verified_email_refused"] is True
                and tasks["temporary_data_removed"] is True and tasks["first_restart_matches"] is True
                and tasks["bodies_verified"] == 7 and tasks["isolated"] == 3
                and tasks["owners"] == history["history"]["stages"]["restart"]["owners"]
                and tasks["route_audit"] == history["audit"]["actions"], "Incomplete lab boundary")
        program = dict(platform=tasks["platform"], sha256=dict(tasks["sha256"]),
                       profile_sha256=tasks["settings_check"]["profile_sha256"])
    digest = signoff._digest(rows)
    require(digest == BASELINES[mode], "Recheck SIM-01 after a source change")
    return dict(inventory_sha256=FIXTURE_SHA256, historical_review_sha256=scope_review.SIGNOFF_SHA256,
                observations_sha256=digest, stages={k: signoff._digest(v) for k, v in rows.items()},
                program=program)


def _controls(data, reference, people, owners):
    """Exercise the independent QA checks on disposable copies of this run's four records."""
    cases = (
        ("missing_participant", lambda p, a: p.pop("SIM-B")),
        ("repeated_record", lambda p, a: p["SIM-B"].update(record_ref=p["SIM-A"]["record_ref"])),
        ("shared_channel", lambda p, a: p["SIM-B"].update(channel_ref=p["SIM-A"]["channel_ref"])),
        ("human_claim", lambda p, a: p["SIM-A"].update(human_confirmed=True)),
        ("moved_history", lambda p, a: p["SIM-B"]["observed"]["visible_after"].append("SIM-Copy-A-01")),
        ("lost_hidden_copy", lambda p, a: p["SIM-A"]["observed"]["hidden_final"].pop()),
        ("reviewer_is_owner", lambda p, a: a["identity"].update(owner_ref=data["common"]["reviewer_ref"])),
        ("other_configuration", lambda p, a: a["proxy"].update(config_ref="SIM-Other")),
        ("other_namespace", lambda p, a: a["identity"].update(namespace="SIM-Other")),
        ("comparison_policy", lambda p, a: a["identity"].update(policy="verified-email")),
        ("longer_assertion", lambda p, a: a["identity"].update(assertion_ttl_seconds=86401)),
        ("proxy_as_deployed", lambda p, a: a["proxy"].update(upstream_tested=True)),
    )
    blocked = []
    for name, change in cases:
        p, a = deepcopy((people, owners))
        change(p, a)
        try:
            scope_review.review(data, reference, p, a)
        except ValueError:
            blocked.append(name)
        else:
            raise Failure("QA accepted inconsistent SIM-01 evidence")
    return blocked


def review(data, reference, tasks, *, live=False):
    require_mock(data)
    require(type(live) is bool and signoff._digest(reference) == scope_review.SIGNOFF_SHA256,
            "Unknown SIM-01 reference")
    mode = "loopback" if live else "offline"
    sources = _sources(tasks, mode)
    people = participants.review(data, reference, tasks, live=live)
    owners = authority.review(data, reference, tasks, live=live)
    scope = scope_review.review(data, reference, people, owners)
    routes = (tasks["T02.2"]["audit"] if live else tasks["T02.2"]["policies"]["explicit-history"])["routes"]
    require(scope["source"] == mode and scope["routes"] == routes and scope["domain_wide"] is False
            and scope["simulated_policies"] == ["explicit-history"] and scope["excluded_policies"] == ["verified-email"]
            and scope["approved_policies"] == scope["human_signatures"] == []
            and scope["validity"] == dict(mode="current_mock_run_only", run_ref=data["common"]["run_ref"],
                                          config_ref=data["common"]["config_ref"], target_expires_at=None)
            and scope["public_gate"] == "keep_closed"
            and all(scope[key] is False for key in ("target_tested", "pilot_approved", "release_approved")),
            "Unexpected review scope")
    records = {r["record_ref"]: signoff._digest(r) for r in (*people.values(), *owners.values())}
    require(len(records) == 4, "Independent records required")
    sources.update(records=records, scope_sha256=signoff._digest(scope))
    result = dict(kind="mock", task="T02.3", source=mode, environment_ref=scope["environment_ref"],
                  run_ref=scope["run_ref"], config_ref=scope["config_ref"], inventory_sha256=FIXTURE_SHA256,
                  participants=people, authorities=owners, scope=scope, sources=sources,
                  historical_controls=list(reference["blocked_controls"]),
                  blocked_controls=_controls(data, reference, people, owners),
                  decision=dict(reference["decision"], reviewer_ref=scope["reviewer_ref"],
                                human_review_performed=False, approved_policies=[]),
                  target_tested=False, release_approved=False, pilot_approved=False, public_gate="keep_closed")
    # This is a reproducibility checksum, never a signature or permission to serve.
    result["review_sha256"] = signoff._digest(result)
    _check_record(result, mode)
    return result


def _check_record(report, mode):
    """Re-read record references independently of the outer review checksum."""
    content = {k: v for k, v in report.items() if k != "review_sha256"}
    sources = report["sources"]
    roles = (*report["participants"].values(), *report["authorities"].values())
    records = {r["record_ref"]: signoff._digest(r) for r in roles}
    require(report["source"] == mode and report["review_sha256"] == signoff._digest(content)
            and sources["observations_sha256"] == BASELINES[mode]
            and sources["inventory_sha256"] == report["inventory_sha256"] == FIXTURE_SHA256
            and sources["historical_review_sha256"] == scope_review.SIGNOFF_SHA256
            and len(records) == 4 and records == sources["records"]
            and sources["scope_sha256"] == signoff._digest(report["scope"])
            and report["public_gate"] == "keep_closed" and report["decision"]["target"] == "not_signed"
            and report["decision"]["human_review_performed"] is False
            and report["decision"]["approved_policies"] == report["decision"]["human_signatures"] == []
            and all(report[k] is False for k in ("target_tested", "pilot_approved", "release_approved")),
            "Review evidence changed")
    program = sources["program"]
    if mode == "loopback":
        require(program["sha256"] == loopback.hashes(program["platform"])
                and program["profile_sha256"] == report["authorities"]["proxy"]["downstream"]["profile_sha256"],
                "Review program changed")
    else:
        require(program is None, "Offline review cannot identify a running program")


def compare(offline, live):
    """Require identical decisions while accounting for the extra downstream observations."""
    _check_record(offline, "offline")
    _check_record(live, "loopback")
    owners = {k: dict(r, evidence_mode="loopback") for k, r in offline["authorities"].items()}
    owners["identity"]["simulated_assertions_checked"] = True
    owners["proxy"]["downstream"] = authority._profile_record()
    require(dict(offline["scope"], source="loopback") == live["scope"]
            and offline["decision"] == live["decision"]
            and signoff._digest(owners) == signoff._digest(live["authorities"])
            and {key: dict(row, source="loopback") for key, row in offline["participants"].items()}
            == live["participants"], "SIM-01 role or scope disagreement")
