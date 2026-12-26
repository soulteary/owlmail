"""Check the handoffs between the three SIM-01 exercises."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import unittest
from unittest.mock import patch

import check
import orchard
import rehearse
from rehearsal_common import require_mock


class RehearsalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.read(check.HERE / "mock.json")
        cls.report = rehearse.run()

    def test_fixed_inventory_only(self):
        require_mock(self.data)
        for section, key, value in (("common", "run_ref", "SIM-02"),
                                    ("common", "environment_ref", "SIM-Other"),
                                    ("T02.0", "channel_a_ref", "SIM-Other"),
                                    ("T17.0", "rto_seconds", 901)):
            altered = deepcopy(self.data)
            altered[section][key] = value
            self.assertEqual(check.inspect(altered)[0], 0)
            with self.subTest(key=key), self.assertRaises(ValueError):
                require_mock(altered)
        with self.assertRaises(ValueError):
            require_mock(check.read(check.HERE / "target.example.json"))

    def test_replay_matches_original_and_is_repeatable(self):
        self.assertEqual(self.report, rehearse.run())
        self.assertFalse(self.report["release_approved"] or self.report["target_tested"])
        self.assertEqual(self.report["public_gate"], "keep_closed")
        old = orchard.simulate(self.data)
        joined = self.report["reconciled"]
        self.assertEqual(old["identity"]["owners"][joined["copy_id"]], joined["owner"])
        self.assertEqual(old["delivery"]["copy_id"], joined["copy_id"])
        self.assertEqual(self.report["tasks"]["T17.1"]["messages"], old["recovery"]["messages"])

    def test_bad_route_stops_before_recovery(self):
        identity = deepcopy(self.report["tasks"]["T02.1"])
        identity["verified_routes"]["b@orchard.test"] = "SIM-A"
        with patch.object(rehearse.identity_mock, "run", return_value=identity), \
                patch.object(rehearse.recovery_mock, "run") as restore:
            with self.assertRaises(ValueError):
                rehearse.run()
            restore.assert_not_called()

    def test_receipt_drift_stops_before_recovery(self):
        for key, value in (("owner", "SIM-A"), ("copies", 2), ("attempts", 2),
                           ("copy_sha256", "0" * 64), ("projection_revision", 1),
                           ("projection_pending_after", True), ("writeback_only", False),
                           ("queue_ref", "SIM-Other"), ("consumer_ref", "SIM-Other"),
                           ("smtp_target_ref", "SIM-Other")):
            receipt = dict(self.report["tasks"]["T16.1"], **{key: value})
            with self.subTest(key=key), patch.object(rehearse.delivery_mock, "run", return_value=(receipt, None)), \
                    patch.object(rehearse.recovery_mock, "run") as restore:
                with self.assertRaises(ValueError):
                    rehearse.run()
                restore.assert_not_called()

    def test_restored_data_must_match_the_receipt(self):
        for key, value in (("restored_state_sha256", "0" * 64), ("ics_sha256", "0" * 64),
                           ("source_unchanged", False), ("permissions_match", False),
                           ("backup_unchanged", False), ("restored", False), ("delivery_records", 2)):
            recovery = deepcopy(self.report["tasks"]["T17.1"])
            section = recovery["backup"] if key in recovery["backup"] else recovery
            section[key] = value
            with self.subTest(key=key), patch.object(rehearse.recovery_mock, "run", return_value=recovery):
                with self.assertRaises(ValueError):
                    rehearse.run()

    def test_cli_omits_private_input_and_partial_reports(self):
        marker = "private-marker"
        for args, expected in (([marker], 2), ([], 1)):
            with patch.object(rehearse, "run", side_effect=ValueError(marker)) as run, \
                    redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                self.assertEqual(rehearse.main(args), expected)
                if args:
                    run.assert_not_called()
                self.assertEqual(out.getvalue(), "")
                self.assertNotIn(marker, err.getvalue())
