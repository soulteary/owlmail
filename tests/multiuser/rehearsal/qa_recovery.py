"""T17.4. Independently reconcile the fixed recovery model and a local candidate run."""
from decimal import Decimal
import re

import context19
import authority
import freeze
from lab import require
from rehearsal_common import require_mock
from signoff import _digest


# Sanitized SIM-01 T17.3 model from batch 26, after removing volatile physical sizes.
MODEL = "0f59ed5e8d268695ad1095022653ce8007bfcf2a79ac5bcea212b8d171a853be"
CONTROLS = ["missing_control", "missing_key_source", "lost_permissions", "attachment_drift", "mixed_checkpoint"]
INTERVALS = ("inventory", "stopped", "checkpoint", "backup", "captured", "incident", "restore",
             "doctor", "first_start", "restart", "accepted", "rollback", "end")
MISSING = dict(base_only=1, after_preservation=0, user_visible=1)


def _same(actual, expected):
    # Distinguish booleans from integer counts, including in nested receipts.
    require(_digest(actual) == _digest(expected), "Inconsistent SIM-01 recovery evidence")


def _historical(data, offline):
    initial, frozen, cold = (offline[k] for k in ("T17.1", "T17.2", "T17.3"))
    _same(frozen, freeze.offline(data, offline))
    model = cold["model"]
    point, backup, clock = model["checkpoint"], initial["backup"], model["timing"]
    require(cold["source"] == "offline" and cold["lab"] is None and model["timing_measured"] is False
            and initial["artifacts"]["executable"] is False and model["candidate_sha256"] ==
            initial["artifacts"]["candidate_sha256"] == data["T17.0"]["candidate_sha256"]
            and point["state_sha256"] == backup["restored_state_sha256"]
            and point["ics_sha256"] == backup["ics_sha256"]
            and point["delivery_id"] == offline["T16.1"]["record"]["delivery_id"]
            and model["blocked_controls"] == CONTROLS, "Different SIM-01 restoration point")
    require(clock["incident_seconds"] - clock["base_seconds"] == clock["base_only_gap_seconds"] == 60
            and clock["incident_seconds"] - model["rollback"]["captured_seconds"] == clock["rpo_seconds"] == 0
            and clock["accepted_seconds"] - clock["incident_seconds"] == clock["rto_seconds"] == 720
            and clock["freeze_seconds"] == 960 <= clock["window_seconds"]
            and _digest(model) == MODEL, "Changed SIM-01 simulated timeline")
    return dict(clock="simulated", initial_copies=model["backup"]["initial_copies"],
                final_copies=model["recovery"]["final_copies"], timing_measured=False)


def _program(joint, lab):
    platform = joint["platform"]
    require(platform in freeze.TARGETS and all(type(joint[k]) is int and joint[k] > 0 for k in ("uid", "gid"))
            and all(joint[k] is True for k in ("gated_refused", "verified_email_refused", "temporary_data_removed"))
            and lab["temporary_data_removed"] is True, "Unexpected SIM-01 lab context")
    profile = authority._profile_record()
    _same(joint["settings_check"], profile)
    _same(joint["T02.3"]["authorities"]["proxy"]["downstream"], profile)
    pair = freeze.profile()["expected_pairs"][platform]
    _same(joint["sha256"], pair)
    binding = dict(platform=platform, sha256=pair, profile_sha256=profile["profile_sha256"])
    for stage in ("T02.3", "T16.4"):
        _same(joint[stage]["sources"]["program"], binding)
    program = dict(binding, native=True, non_root=True, form="local_binary",
                   browser_checked=joint["T16.2"]["browser"] is not None)
    _same(joint["T17.2"]["observed_program"], program)
    _same(lab["program"], program)
    return program


def _nanos(value):
    require(type(value) in (int, float) and 0 <= value < 2**63 / 1_000_000, "Invalid elapsed time")
    scaled = Decimal(str(value)) * 1_000_000
    require(scaled == int(scaled), "Sub-nanosecond lab timing")
    return int(scaled)


def _measure(row, delta):
    times = row["timing_ms"]
    intervals = times["intervals"]
    require(set(intervals) == set(INTERVALS)
            and set(times) == {"intervals", "base_only_gap", "preserved_gap", "rto", "freeze"},
            "Incomplete lab timeline")
    ns = [_nanos(intervals[k]) for k in INTERVALS]
    require(sum(ns[3:5]) > 0 and sum(ns[6:11]) > 0, "Missing capture or isolated acceptance")
    # The incident is declared after preserving the delta. Acceptance excludes
    # the separate rollback and reconciliation, which both count towards pause.
    for key, spans in (("base_only_gap", ns[3:6]), ("preserved_gap", ns[5:6]),
                       ("rto", ns[6:11]), ("freeze", ns)):
        require(_nanos(times[key]) == sum(spans), "Wrong lab timing boundary")
    _same(row, dict(clock="monotonic_ns", timing_measured=True, timing_ms=times, missing=MISSING,
                    imported=False, ingress_reopened=False, service_resumed=False, target_verified=False))
    require(delta["outcome"] == "unknown" and delta["captured_offline"] is delta["reconciled"] is True
            and delta["imported"] is delta["user_available"] is delta["resend_approved"] is False,
            "Unexpected reopening or resend")
    _same([delta[k] for k in ("delta_attempts", "missing_attempts", "delta_copies", "missing_copies",
                              "missing_base_copies", "unrecoverable_copies", "user_available_delta_copies",
                              "automatic_resends", "preserved_files")], [1, 1, 1, 1, 0, 0, 0, 0, 6])


def _archive(initial, backup):
    digests = [backup[k] for k in ("archive_sha256", "manifest_sha256")]
    require(all(re.fullmatch("[0-9a-f]{64}", h) and len(set(h)) > 1 for h in digests)
            and digests[0] != digests[1] and all(type(n) is int and n > 0 for n in
                                                (initial["bytes"], backup["bytes"], backup["archive_bytes"])),
            "Invalid local recovery inventory")
    _same(initial, dict(bytes=initial["bytes"], ics_sha256=initial["ics_sha256"], files=23,
                        directories=14, local_owner_and_modes_match=True))
    _same(backup, dict(bytes=backup["bytes"], archive_bytes=backup["archive_bytes"], files=initial["files"],
                       directories=initial["directories"], archive_files=21, materials_files=2,
                       archive_sha256=digests[0], manifest_sha256=digests[1], hidden_files=8,
                       database_count=2, mail_files=7, metadata_files=7, separate_materials=True,
                       source_unchanged=True, backup_unchanged=True, local_owner_and_modes_match=True))


def _restore(offline, joint, lab):
    initial = joint["T17.1"]
    receipt = offline["T16.1"]
    _archive(initial["backup"], lab["backup"])
    require(initial["backup"]["ics_sha256"] == receipt["ics_sha256"]
            and all(initial[k] is True for k in ("source_unchanged", "backup_unchanged", "doctor_read_only",
                                                 "restored", "restart_matches", "rollback_matches"))
            and initial["blocked_controls"] == lab["controls"] == CONTROLS, "Missing recovery control")
    first_times = initial["timing_ms"]
    require(set(first_times) == {"backup", "checkpoint", "doctor", "first_start", "inventory", "restart", "restore",
                                 "rollback", "rollback_doctor", "rollback_start"}
            and sum(_nanos(n) for n in first_times.values()) > 0, "Incomplete first recovery")
    visible = {"SIM-A": 2, "SIM-B": 2}
    point = dict(visible=visible, same_ids=True, cross_read_status=404, delivery_ref=receipt["record"]["delivery_id"],
                 attempts=1, copies=1, projection_revision=receipt["projection_revision"],
                 ics_sha256=receipt["ics_sha256"], upstream_matches=True, smtps_ready=True)
    _same(initial["snapshot"], point)
    routes = offline["T02.2"]["policies"]["explicit-history"]["routes"]
    _same(lab["checkpoint"], dict(routes=routes, identities=2, mail=7, isolated=3, read=2, cleanup_pending=0,
                                  merge_pending=0, stopped=True, limits={"multiuser-max-messages": 3,
                                  "mail-max-messages": 8}, available_global=1,
                                  available_personal={user: 1 for user in visible}))
    for key, starts in (("recovery", 2), ("rollback", 1)):
        _same(lab[key], dict(starts=starts, snapshot=point, doctor_read_only=True, from_original_backup=True,
                             checkpoint_matches=True, over_capacity_probe_status=451,
                             personal={user: dict(total=n, read=1, unread=n - 1) for user, n in visible.items()}))
    _measure(lab["measurement"], lab["delta"])
    return dict(clock="monotonic_ns", intervals_checked=len(INTERVALS), timing_measured=True,
                base_copies=7, recovery_starts=2, rollback_starts=1, materials_files=2)


def verify(data, offline, joint=None):
    """Inspect completed observations only. No new program, listener or restore."""
    require_mock(data)
    historical = _historical(data, offline)
    program = measured = None
    if joint is not None:
        frozen, cold = joint["T17.2"], joint["T17.3"]
        require(cold["source"] == "loopback" and cold["model"] is None, "Wrong recovery source")
        program = _program(joint, cold["lab"])
        _same(frozen, freeze.checked_record(data, offline, joint, program, frozen["load_result"]))
        measured = _restore(offline, joint, cold["lab"])
    return dict(source="offline" if joint is None else "loopback", fixture_only=joint is None,
                program=program, historical=historical, measured=measured, controls=list(CONTROLS),
                missing=dict(MISSING), storage_owner_ref=data["T17.0"]["storage_owner_ref"],
                target_verified=False, service_resumed=False)
