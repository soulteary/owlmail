"""T17.3 offline replay, review boundary and loopback elapsed time accounting."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import context19
import cold_model
import restore_mock
import signoff


class ColdModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.raw = restore_mock.run(cls.data)
        cls.report = cold_model.rehearse(cls.data)

    def test_reviewed_model_and_redaction(self):
        original = deepcopy(self.raw)
        for name in ("bytes", "archive_sha256", "manifest_sha256"):
            original["backup"].pop(name)
        self.assertEqual(signoff._digest(original), self.report["model_sha256"])
        self.assertEqual(self.report["model_sha256"],
                         "32c7776f95eb6473a1bc64363151a1feaa05ab352ef8a9d055048a86c35d7647")
        self.assertEqual(self.report["public_gate"], "keep_closed")
        for key in ("ingress_open", "service_resumed", "release_approved", "pilot_approved",
                    "timing_measured", "target_tested", "target_verified"):
            self.assertIs(self.report[key], False)
        text = json.dumps(self.report)
        for value in ("@", "/", "\\", "address", "Mock content", "archive_sha256", "manifest_sha256"):
            self.assertNotIn(value, text)

    def test_only_local_physical_fields_may_vary(self):
        other = deepcopy(self.raw)
        other["backup"].update(bytes=12345, archive_sha256="a" * 64, manifest_sha256="b" * 64)
        before = deepcopy(other)
        with patch.object(restore_mock, "run", return_value=other):
            self.assertEqual(cold_model.rehearse(self.data), self.report)
        self.assertEqual(other, before)

    def test_inventory_checked_before_replay(self):
        other = deepcopy(self.data)
        other["T17.0"]["rto_seconds"] += 1
        with patch.object(restore_mock, "run") as replay:
            with self.assertRaises(ValueError):
                cold_model.rehearse(other)
            replay.assert_not_called()

    def test_refuse_drift_without_echoing_it(self):
        for group, key, value in (
            ("backup", "bytes", True), ("backup", "manifest_sha256", None),
            ("backup", "archive_sha256", self.raw["backup"]["manifest_sha256"]),
            ("freeze", "writers", 1), ("recovery", "copies", {}), ("recovery", "routes", {}),
            ("rollback", "imported", True), ("timing", "rpo_seconds", 60),
            ("checkpoint", "point", "/private/place"), ("prior_evidence", "rerun", True),
        ):
            drift = deepcopy(self.raw)
            drift[group][key] = value
            with self.subTest(group=group, key=key), patch.object(restore_mock, "run", return_value=drift):
                with self.assertRaisesRegex(ValueError, "^Invalid SIM-01 cold recovery model$"):
                    cold_model.rehearse(self.data)

    def test_stop_recovery_and_rejections(self):
        report = self.report
        self.assertEqual(report["freeze"]["order"], ["pause_producer", "pause_claims", "inventory_attempts",
                                                     "close_ingress", "join_maintenance", "close_writers",
                                                     "check_exclusive"])
        for key in ("writers", "in_flight", "unknown"):
            self.assertEqual(report["freeze"][key], 0)
        self.assertEqual(report["recovery"]["order"], ["receipt_journal", "load_mail", "pending_cleanup",
                                                       "merge_journal", "first_maintenance"])
        self.assertTrue(report["restart_matches"] and report["rollback_matches"])
        self.assertTrue(report["backup"]["source_unchanged"] and report["backup"]["backup_unchanged"])
        self.assertEqual(report["blocked_controls"], ["missing_control", "missing_key_source", "lost_permissions",
                                                      "attachment_drift", "mixed_checkpoint"])
        self.assertEqual([a["reason"] for a in report["alerts"]],
                         report["blocked_controls"] + ["post_checkpoint_unknown", "deferred_at_limit"])

    def test_routes_copies_and_cleanup(self):
        graph = self.report["recovery"]
        self.assertEqual((self.report["backup"]["initial_copies"], graph["final_copies"]), (12, 11))
        self.assertEqual((graph["retained"], graph["pending"], graph["deferred"]), (3, 1, 1))
        self.assertEqual(graph["deleted"], ["SIM-Deleted", "SIM-Expired"])
        copies = graph["copies"]
        self.assertTrue(set(graph["deleted"] + ["SIM-Delta-B"]).isdisjoint(copies))
        self.assertEqual(graph["routes"], {"SIM-Route-A": ["SIM-B", 4], "SIM-Route-B": ["blocked", 3],
                                           "SIM-Route-A2": ["SIM-A", 2]})
        self.assertEqual(copies["SIM-Copy-A-01"]["route"], copies["SIM-Copy-B-02"]["route"])
        self.assertEqual(copies["SIM-Shared-A"]["raw_sha256"], copies["SIM-Shared-B"]["raw_sha256"])
        self.assertEqual(copies["SIM-Copy-B-01"]["attachment_sha256"], self.report["checkpoint"]["ics_sha256"])
        for label, read, limit in (("A", "SIM-Shared-A", 3), ("B", "SIM-Copy-B-01", 4)):
            name = "SIM-" + label
            visible = ["SIM-Copy-" + label + suffix for suffix in ("-01", "-02")] + ["SIM-Shared-" + label]
            self.assertEqual(graph["visible"][name], visible)
            self.assertEqual(graph["read"][name], [read])
            self.assertEqual((graph["limits"][name], graph["remaining"][name]), (limit, limit - 3))
        for name in ("SIM-Past-A", "SIM-Past-A2", "SIM-Past-B", "SIM-Wait", "SIM-Deferred"):
            self.assertIsNone(copies[name]["owner"])

    def test_scripted_time_and_missing_counts(self):
        clock, delta = self.report["timing"], self.report["rollback"]
        self.assertEqual(clock["clock"], "simulated")
        self.assertEqual((clock["base_only_gap_seconds"], clock["rpo_seconds"]), (60, 0))
        self.assertEqual((clock["rto_seconds"], clock["freeze_seconds"], clock["window_seconds"]), (720, 960, 1800))
        self.assertEqual(self.report["missing"], dict(base_only=1, after_preservation=0, user_visible=1))
        self.assertEqual((delta["delta_copies"], delta["delta_attempts"], delta["automatic_resends"]), (1, 1, 0))
        self.assertEqual(delta["outcome"], "unknown")
        self.assertFalse(delta["imported"] or delta["previous_version_accepted"])


class ColdTimingTests(unittest.TestCase):
    def setUp(self):
        # Unequal intervals make wrong start/end points visible. Use an origin too
        # large for float nanoseconds to check that subtraction precedes conversion.
        ticks = (0, 1, 3, 6, 10, 15, 21, 28, 36, 45, 55, 66, 78, 91)
        self.marks = {k: 10**18 + tick * 1_000_001 for k, tick in zip(cold_model.MARKS, ticks)}

    def test_local_intervals_exclude_user_reopening(self):
        report = cold_model.measure(self.marks)
        timing = report["timing_ms"]
        self.assertEqual(report["clock"], "monotonic_ns")
        self.assertIs(report["timing_measured"], True)
        self.assertEqual(timing["intervals"], {k: n * 1_000_001 / 1_000_000
                                                for n, k in enumerate(cold_model.MARKS[1:], 1)})
        self.assertEqual((timing["base_only_gap"], timing["preserved_gap"]), (15.000015, 6.000006))
        self.assertEqual((timing["rto"], timing["freeze"]), (45.000045, 91.000091))
        self.assertEqual(report["missing"], dict(base_only=1, after_preservation=0, user_visible=1))
        for key in ("service_resumed", "ingress_reopened", "imported", "target_verified"):
            self.assertIs(report[key], False)
        self.assertNotIn(str(10**18), json.dumps(report))
        shifted = {name: ns - 10**18 for name, ns in self.marks.items()}
        self.assertEqual(cold_model.measure(shifted), report)

    def test_adjacent_marks_may_share_a_clock_tick(self):
        tied = dict(self.marks, incident=self.marks["captured"])
        report = cold_model.measure(tied)
        self.assertEqual(report["timing_ms"]["preserved_gap"], 0)
        self.assertEqual(report["missing"]["user_visible"], 1)

    def test_missing_reordered_or_invalid_clock_values(self):
        incomplete = self.marks.copy()
        incomplete.pop("doctor")
        cases = [None, incomplete, dict(self.marks, reopened=0), dict.fromkeys(cold_model.MARKS, 0),
                 dict(self.marks, restore=self.marks["captured"])]
        cases.extend(dict(self.marks, pause=value) for value in (False, -1, 0.0, "0", None, 2**63))
        for index, marks in enumerate(cases):
            with self.subTest(case=index), self.assertRaises(ValueError):
                cold_model.measure(marks)


if __name__ == "__main__":
    unittest.main()
