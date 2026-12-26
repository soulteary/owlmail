"""Cross-check SIM-01 at the boundaries between identity, delivery and offline operations."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import shutil
import unittest
from unittest.mock import patch

import check
import history
from history_mock import A, B, NEW, ORIGINAL, OTHER
import orchard


class HistoryReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = history.run()
        cls.explicit, cls.verified = (cls.report["policies"][key] for key in history.POLICIES)
        cls.reference = orchard.rehearsal_state(check.read(check.HERE / "mock.json"))

    def test_repeatable_and_mock_only(self):
        self.assertEqual(history.run(), self.report)
        self.assertEqual(self.report["configured_policy"], "explicit-history")
        self.assertEqual(self.report["comparison_only"], "verified-email")
        self.assertFalse(self.report["target_tested"] or self.report["release_approved"])
        self.assertEqual(self.report["public_gate"], "keep_closed")
        self.assertNotIn("Mock content for", json.dumps(self.report))
        with patch.object(check, "read", return_value=check.read(check.HERE / "target.example.json")), \
                patch.object(history, "_run_policy") as run, self.assertRaises(ValueError):
            history.run()
        run.assert_not_called()

    def test_claims_and_visibility_across_restarts(self):
        self.assertEqual(self.explicit["continuity"], [])
        self.assertEqual(self.explicit["messages"], self.reference["messages"])
        self.assertEqual(self.verified["claims"], {ORIGINAL: "merged", OTHER: "direct", NEW: "merged"})
        for result, expected in (
                (self.explicit, [(0, 0, 2, 0), (0, 0, 2, 0), (0, 0, 0, 2), (1, 1, 0, 2),
                                 (1, 1, 1, 2), (1, 1, 0, 3), (1, 1, 0, 3), (2, 2, 0, 3)]),
                (self.verified, [(0, 0, 2, 0), (0, 0, 2, 0), (1, 1, 0, 0), (2, 2, 0, 0),
                                 (2, 2, 1, 0), (3, 2, 0, 0), (3, 2, 0, 0), (4, 3, 0, 0)])):
            self.assertEqual([(r["A"], r["B"], r["pending"], r["isolated"]) for r in result["stages"]],
                             expected)
            self.assertEqual(result["blocked_claims"], {ORIGINAL: "conflict", OTHER: "conflict"})
            self.assertTrue(result["old_logins_invalidated"] and result["conflict_before_reassignment"])
            self.assertTrue(result["stale_recipient_rejected"])
            before, after, reopened = result["stages"][-3:]
            self.assertEqual(before["owners"], after["owners"])
            self.assertEqual(reopened["owners"], {**before["owners"], "SIM-Copy-A-02": A, "SIM-Copy-B-02": B})
            self.assertEqual(reopened["owners"]["SIM-Copy-A-01"], A)
            self.assertEqual(result["routes"][OTHER]["state"], "blocked")

    def test_equal_counts_cannot_hide_a_swap(self):
        for i in (3, 6, 7):
            bad = deepcopy(self.explicit)
            owners = bad["stages"][i]["owners"]
            owners["SIM-Copy-A-01"], owners["SIM-Copy-B-01"] = B, A
            with self.subTest(stage=i), self.assertRaisesRegex(ValueError, "Ownership drift"):
                history._verify(bad, self.reference, "explicit-history")

    def test_audit_and_checkpoint_binding(self):
        checkpoints, confirmations, ids = set(), set(), set()
        for result in (self.explicit, self.verified):
            first, second = result["backups"]
            self.assertEqual((first["messages"], second["messages"]), (4, 5))
            self.assertTrue(first["history_unchanged"] and second["history_unchanged"])
            for addr in (ORIGINAL, OTHER):
                self.assertEqual(first["after"][addr], second["before"][addr])
            self.assertEqual(second["after"], result["routes"])
            for event, backup in zip(result["audit"], (first, first, second)):
                self.assertEqual(event["checkpoint_sha256"], backup["state_sha256"])
                self.assertEqual(event["route_id"], backup["before"][event["address"]]["id"])
                checkpoints.add(event["checkpoint_sha256"])
                confirmations.add(event["confirmation"])
                ids.add(event["audit_id"])
        self.assertEqual((len(checkpoints), len(confirmations), len(ids)), (4, 6, 6))

    def test_damaged_copy_stops_before_route_edit(self):
        copy = shutil.copytree
        for name in ("history.sqlite", "routes.sqlite"):
            def damage(source, target):
                copy(source, target)
                (target / name).write_bytes(b"incomplete")

            with self.subTest(name=name), patch.object(shutil, "copytree", damage), \
                    patch.object(history.Routes, "apply") as apply, self.assertRaisesRegex(ValueError, "Backup drift"):
                history.run()
            apply.assert_not_called()

    def test_no_partial_report_when_continuity_is_missing(self):
        for address in (ORIGINAL, OTHER, NEW):
            partial = dict(history.PROOFS)
            del partial[address]
            with self.subTest(address=address), patch.object(history, "PROOFS", partial), \
                    redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                self.assertEqual(history.main([]), 1)
                self.assertEqual(out.getvalue(), "")
                self.assertNotIn(address, err.getvalue())

    def test_cli_does_not_read_or_echo_arguments(self):
        with patch.object(history, "run") as run, redirect_stdout(StringIO()) as out, \
                redirect_stderr(StringIO()) as err:
            self.assertEqual(history.main(["private-marker"]), 2)
            run.assert_not_called()
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn("private-marker", err.getvalue())
