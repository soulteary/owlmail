"""T17.2. Bind the SIM-01 rehearsal to the reviewed lab pair without opening a release gate."""
from math import isfinite

import context19
import check
import delivery_decision
import freeze_load
from lab import require
import loopback
from rehearsal_common import FIXTURE_SHA256, require_mock
import release_review
from signoff import _digest


# Canonical Batch 24 offline results. Lab binaries are distinct from the
# non-executable T17.0 fixtures and from future distribution artifacts.
TASKS = ("T02.1", "T02.2", "T02.3", "T16.1", "T16.2", "T16.3", "T16.4", "T17.1")
OFFLINE = "be89e4f20b9a10db466bb8945e2650588afd8324afebc9e5780eea56dd05243a"
PAIR = "adcfdd91f60fe4a3d26c55154b462875b7745cdf7fde5a32fd9d2b2c6601b591"
VERSION = "0.16.0-p04-review"
TARGETS = ("darwin/arm64", "linux/arm64")
FLAGS = ["-mod=readonly", "-trimpath", "-buildvcs=false", "-ldflags",
         "-s -w -X github.com/soulteary/version-kit/v4.Version=" + VERSION]


def profile():
    pair = check.read(check.HERE / "p02.v0.16.0.json")
    require(_digest(pair) == PAIR and pair["toolchain"] == "go1.27.5", "Recheck P02 provenance")
    gated = pair["builds"]["gated"]
    return dict(expected_pairs={platform: loopback.hashes(platform) for platform in TARGETS},
                go=pair["toolchain"], version=VERSION, build_flags=list(FLAGS), package="./cmd/owlmail",
                cgo_enabled=False, build_tags=[], control_commit=gated["commit"], control_version=gated["version"],
                control_manifest_sha256=PAIR, lab_only=True)


def _record(data, stages, historical, program=None, sample=None):
    cfg = data["common"]
    record = dict(task="T17.2", kind="mock", environment_ref=cfg["environment_ref"], run_ref=cfg["run_ref"],
                  config_ref=cfg["config_ref"], inventory_sha256=FIXTURE_SHA256, source="offline" if program is None
                  else "loopback", sources={k: _digest(stages[k]) for k in TASKS},
                  identity_review_sha256=stages["T02.3"]["review_sha256"],
                  delivery_review_sha256=stages["T16.4"]["review_sha256"], historical=historical,
                  lab_profile=profile(), observed_program=program, load_plan=freeze_load.plan(), load_result=sample,
                  required_separate_checks=["source_and_build_manifest", "cli_and_browser", "native_image",
                                            "standalone_upgrade_rollback", "capacity_at_target"],
                  target_tested=False, human_signatures=[], published=False, release_candidate_frozen=False,
                  release_approved=False, pilot_approved=False, public_gate="keep_closed")
    return dict(record, record_sha256=_digest(record))


def offline(data, stages):
    require_mock(data)
    require(_digest({k: stages[k] for k in TASKS}) == OFFLINE, "Recheck SIM-01 before freezing a lab build")
    historical = release_review.freeze(data, stages["T17.1"]["artifacts"])
    return _record(data, stages, historical)


def _program(data, reference, stages, joint):
    expected = offline(data, stages)
    require(_digest(stages["T17.2"]) == _digest(expected), "Different offline freeze")
    # Recompute T16.4, including identity, delivery, disposition and program bindings.
    current = delivery_decision.review(data, reference, stages, joint)
    require(_digest(current) == _digest(joint["T16.4"]), "Stale local delivery review")
    platform = joint["platform"]
    pins = expected["lab_profile"]["expected_pairs"][platform]
    require(joint["sha256"] == pins and all(type(joint[k]) is int and joint[k] > 0 for k in ("uid", "gid"))
            and joint.get("pilot_approved", False) is False and joint.get("public_gate", "keep_closed") == "keep_closed"
            and joint["gated_refused"] is True and joint["verified_email_refused"] is True
            and joint["temporary_data_removed"] is True, "Unexpected candidate or system profile")
    restore = joint["T17.1"]
    # T02.3 binds all recovery fields except elapsed times and generated backup bytes.
    times = restore["timing_ms"]
    require(set(times) == {"backup", "checkpoint", "doctor", "first_start", "inventory", "restart", "restore",
                           "rollback", "rollback_doctor", "rollback_start"}
            and all(type(v) in (float, int) and isfinite(v) and v >= 0 for v in times.values())
            and type(restore["backup"]["bytes"]) is int and restore["backup"]["bytes"] > 0,
            "Missing local recovery observations")
    return dict(platform=platform, sha256=pins, native=True, form="local_binary", non_root=True,
                profile_sha256=joint["settings_check"]["profile_sha256"],
                browser_checked=joint["T16.2"]["browser"] is not None)


def live(candidate, gated, data, reference, stages, joint):
    program = _program(data, reference, stages, joint)
    sample = freeze_load.exercise(candidate, gated, joint)
    return checked_record(data, stages, joint, program, sample)


def checked_record(data, stages, joint, program, sample):
    """Validate the same measured sample again before a later recovery drill."""
    plan = freeze_load.plan()
    times, sizes = sample["submission_us"], sample["per_wave_mail_bytes"]
    per_wave = plan["concurrent_senders"] * plan["recipients_per_message"] * plan["bytes_per_attachment"]
    require(type(times) is list and type(sizes) is list and len(times) == plan["transactions"]
            and len(sizes) == plan["waves"] and all(type(n) is int and n > 0 for n in times + sizes)
            and all(current - previous >= per_wave for previous, current in zip([0] + sizes, sizes)),
            "Incomplete load measurements")
    expected = dict(plan, checked_copies=plan["copies"], restart_matches=True, cross_read_status=404,
                    temporary_data_removed=True, submission_us=times, max_submission_us=max(times),
                    per_wave_mail_bytes=sizes, max_mail_bytes_sampled=max(sizes))
    require(_digest(sample) == _digest(expected), "Inconsistent sample scope or outcome")
    return _record(data, joint, stages["T17.2"]["historical"], program, sample)
