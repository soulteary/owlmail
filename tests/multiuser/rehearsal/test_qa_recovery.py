"""T17.4 recovery review uses only offline fixtures and synthetic observation fragments."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import context19
import authority
import freeze
import lab
import qa_recovery as qa
import run


def measurements():
    # Deliberately distinct durations. Wrong boundaries cannot cancel one another.
    parts = dict(zip(qa.INTERVALS, range(1, 14)))
    times = dict(intervals=parts, base_only_gap=15, preserved_gap=6, rto=45, freeze=91)
    record = dict(clock="monotonic_ns", timing_measured=True, timing_ms=times, missing=dict(qa.MISSING),
                  imported=False, ingress_reopened=False, service_resumed=False, target_verified=False)
    delta = dict(outcome="unknown", captured_offline=True, reconciled=True, imported=False,
                 user_available=False, resend_approved=False, delta_attempts=1, missing_attempts=1,
                 delta_copies=1, missing_copies=1, missing_base_copies=0, unrecoverable_copies=0,
                 user_available_delta_copies=0, automatic_resends=0, preserved_files=6)
    return record, delta


def archive():
    initial = dict(directories=14, files=23, ics_sha256="ab" * 32, bytes=1100, local_owner_and_modes_match=True)
    backup = dict(directories=14, files=23, bytes=1200, archive_files=21, archive_bytes=1600, hidden_files=8,
                  archive_sha256="cd" * 32, manifest_sha256="ef" * 32, database_count=2, mail_files=7,
                  metadata_files=7, materials_files=2, separate_materials=True, source_unchanged=True,
                  backup_unchanged=True, local_owner_and_modes_match=True)
    return initial, backup


class RecoveryReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.offline = run.run()["offline"]

    def test_offline_scope_no_local_probe(self):
        with patch("socket.socket", side_effect=AssertionError), patch("subprocess.Popen", side_effect=AssertionError):
            result = qa.verify(self.data, self.offline)
        self.assertIsNone(result["program"])
        self.assertIsNone(result["measured"])
        self.assertIs(result["fixture_only"], True)
        self.assertIs(result["target_verified"], False)
        self.assertEqual(result["historical"]["initial_copies"], 12)
        self.assertEqual(result["historical"]["final_copies"], 11)
        self.assertEqual(result["missing"]["user_visible"], 1)

    def test_mixed_model_or_changed_checkpoint(self):
        for area, key, value in (("checkpoint", "state_sha256", "0" * 64), ("timing", "rto_seconds", 600),
                                 ("missing", "user_visible", 0), ("rollback", "imported", True)):
            bad = deepcopy(self.offline)
            bad["T17.3"]["model"][area][key] = value
            with self.subTest(area=area), self.assertRaises(lab.Failure):
                qa.verify(self.data, bad)

    def test_text_pair_cannot_be_promoted(self):
        bad = deepcopy(self.offline)
        bad["T17.1"]["artifacts"]["executable"] = True
        with self.assertRaises(lab.Failure):
            qa.verify(self.data, bad)

    def test_pair_and_profile_at_each_stage(self):
        for platform in freeze.TARGETS:
            profile = authority._profile_record()
            pins = freeze.profile()["expected_pairs"][platform]
            source = dict(platform=platform, sha256=pins, profile_sha256=profile["profile_sha256"])
            program = dict(source, native=True, non_root=True, form="local_binary", browser_checked=False)
            joint = dict(platform=platform, settings_check=profile, sha256=pins, uid=1000, gid=1000,
                         gated_refused=True, verified_email_refused=True, temporary_data_removed=True)
            joint.update({"T02.3": dict(sources=dict(program=source), authorities=dict(proxy=dict(downstream=profile))),
                          "T16.2": dict(browser=None), "T16.4": dict(sources=dict(program=source)),
                          "T17.2": dict(observed_program=program)})
            lab_row = dict(temporary_data_removed=True, program=program.copy())
            self.assertEqual(qa._program(joint, lab_row), program)
            for key, value in (("platform", "other"), ("profile_sha256", "f" * 64), ("sha256", dict(pins, gated="")),
                               ("native", 1), ("browser_checked", True)):
                with patch.dict(lab_row["program"], {key: value}), self.assertRaises(lab.Failure):
                    qa._program(joint, lab_row)
            with patch.dict(joint, {"uid": 0}), self.assertRaises(lab.Failure):
                qa._program(joint, lab_row)

    def test_archive_accounting_and_partition(self):
        initial, backup = archive()
        qa._archive(initial, backup)
        for key, value in (("materials_files", 1), ("separate_materials", False), ("mail_files", 6),
                           ("metadata_files", 6), ("hidden_files", 7), ("database_count", 1),
                           ("archive_files", 23), ("archive_bytes", True), ("bytes", -1), ("files", 23.0),
                           ("archive_sha256", backup["manifest_sha256"]), ("manifest_sha256", "0" * 64),
                           ("source_unchanged", False), ("backup_unchanged", False)):
            with self.subTest(key=key), patch.dict(backup, {key: value}), self.assertRaises(lab.Failure):
                qa._archive(initial, backup)

    def test_exact_nanosecond_recalculation(self):
        row, delta = measurements()
        qa._measure(row, delta)
        self.assertEqual(qa._nanos(2.010189), 2010189)
        for key in ("base_only_gap", "preserved_gap", "rto", "freeze"):
            row, delta = measurements()
            row["timing_ms"][key] += 0.000001
            with self.subTest(key=key), self.assertRaises(lab.Failure):
                qa._measure(row, delta)

    def test_adjacent_events_can_share_one_tick(self):
        row, delta = measurements()
        times = row["timing_ms"]
        times["intervals"]["incident"] = 0
        times.update(base_only_gap=9, preserved_gap=0, freeze=85)
        qa._measure(row, delta)
        times["intervals"].update(captured=0, backup=0)
        times.update(base_only_gap=0, freeze=76)
        with self.assertRaises(lab.Failure):
            qa._measure(row, delta)

    def test_missing_spans_and_bad_clock(self):
        for value in (True, -1, 0.0000001, float("inf"), float("nan"), "1"):
            with self.subTest(value=value), self.assertRaises(lab.Failure):
                qa._nanos(value)
        row, delta = measurements()
        with patch.dict(row, {"clock": "simulated"}), self.assertRaises(lab.Failure):
            qa._measure(row, delta)
        for key in qa.INTERVALS:
            row, delta = measurements()
            del row["timing_ms"]["intervals"][key]
            with self.subTest(key=key), self.assertRaises(lab.Failure):
                qa._measure(row, delta)

    def test_preservation_cannot_imply_service_resumed(self):
        row, delta = measurements()
        for key in ("target_verified", "service_resumed", "ingress_reopened", "imported"):
            with patch.dict(row, {key: True}), self.assertRaises(lab.Failure):
                qa._measure(row, delta)
        with patch.dict(row["missing"], {"user_visible": 0}), self.assertRaises(lab.Failure):
            qa._measure(row, delta)
        for key, value in (("automatic_resends", 1), ("user_available", True), ("captured_offline", False),
                           ("outcome", "accepted"), ("missing_copies", True), ("missing_attempts", 0)):
            with patch.dict(delta, {key: value}), self.assertRaises(lab.Failure):
                qa._measure(row, delta)
