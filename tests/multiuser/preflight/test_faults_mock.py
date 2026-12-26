"""Regression checks for the synthetic T16.3 ledger and reconciliation cases."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import check
import faults_mock as faults


class FaultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.read(check.HERE / "mock.json")
        cls.report = faults.run(cls.data)
        cls.cases = cls.report["cases"]
        cls.control = cls.report["unresolved_control"]

    def test_mock_boundary_and_determinism(self):
        for bad in (check.read(check.HERE / "target.example.json"),
                    {**self.data, "common": dict(self.data["common"], run_ref="SIM-02")}):
            with self.assertRaises(ValueError):
                faults.run(bad)
        self.assertEqual(json.loads(json.dumps(self.report)), faults.run(self.data))
        self.assertFalse(self.report["target_tested"] or self.report["live_delivery"] or self.report["release_approved"])
        self.assertEqual(self.report["system_account_read_status"], 401)
        self.assertEqual(self.report["external_deliveries"], 0)
        self.assertEqual(self.report["public_gate"], "keep_closed")

    def test_persisted_ledger_and_recipient_evidence(self):
        rows = [*self.cases.values(), self.control]
        for key in ("event_id", "task_id", "delivery_id", "snapshot_sha256"):
            self.assertEqual(len({r[key] for r in rows}), 13)
        for row in rows:
            final = row["timeline"][-1]
            self.assertEqual(final["second"], 180)
            self.assertTrue(final["archived"] and not final["projection_pending"])
            self.assertEqual(final["projection_revision"], row["revision"])
            self.assertEqual(final["attempts"], len(row["attempt_log"]))
            self.assertEqual(final["copies"], len(row["copy_ids"]))
            self.assertEqual(row["unexpected_resends"], 0)
            if row["copies"]:
                self.assertEqual((row["recipient"], row["recipient_owner"]), ("a@orchard.test", "SIM-B"))
            for entry in row["attempt_log"]:
                self.assertEqual((entry["delivery_id"], entry["target"]), (row["delivery_id"], "SIM-Owl"))

    def test_rejection_and_safe_backoff(self):
        for name, state, starts, count in (("domain", "failed", [0], 0), ("tls", "failed", [0, 30], 0),
                                          ("offline", "failed", [0, 30], 0),
                                          ("safe_retry", "accepted", [0, 30], 1),
                                          ("authorization_changed", "cancelled", [], 0)):
            row = self.cases[name]
            self.assertEqual((row["state"], row["copies"]), (state, count))
            self.assertEqual([a["started"] for a in row["attempt_log"]], starts)
            if len(starts) == 2:
                self.assertEqual(row["attempt_log"][0]["outcome"], "retry_wait")
                self.assertIn((29, "submission_refused"), [(t["second"], t["event"]) for t in row["timeline"]])

    def test_lease_fencing_and_stale_hold(self):
        lease = self.cases["lease_takeover"]
        self.assertEqual([(t["second"], t["event"]) for t in lease["timeline"] if t["second"] in (14, 15)],
                         [(14, "lease_refused"), (15, "leased"), (15, "submission_refused"),
                          (15, "submitting"), (15, "data_250")])
        stale = self.cases["stale_submission"]
        self.assertEqual([(t["second"], t["state"]) for t in stale["timeline"] if t["second"] in (119, 120)],
                         [(119, "submitting"), (120, "unknown")])
        self.assertEqual(stale["attempt_log"][0]["finished"], 120)
        self.assertEqual((stale["attempts"], stale["copies"]), (1, 1))

    def test_interrupted_projection_and_replay(self):
        for name in ("quit_failed", "writeback_interrupted", "duplicate_wakeup"):
            row = self.cases[name]
            self.assertEqual((row["state"], row["attempts"], row["copies"]), ("accepted", 1, 1))
            self.assertEqual(row["projection_revision"], 2)
        trace = self.cases["writeback_interrupted"]["timeline"]
        self.assertEqual([(t["event"], t["projection_pending"], t["projection_revision"]) for t in trace
                          if t["event"] in ("php_unavailable", "projected", "projection_ignored")],
                         [("php_unavailable", True, 0), ("projected", False, 2), ("projection_ignored", False, 2)])

    def test_independent_review_does_not_requeue(self):
        for row, copies, disposition, action in (
                (self.cases["data_lost_received"], 1, "confirmed_received", "no_resend"),
                (self.cases["data_lost_not_received"], 0, "confirmed_not_received", "separate_approval_new_linked_id"),
                (self.control, 0, "unresolved", "isolate_and_block")):
            self.assertEqual((row["state"], row["attempts"], row["copies"]), ("unknown", 1, copies))
            review = row["manual_review"]
            self.assertEqual((review["delivery_id"], review["disposition"], review["action"]),
                             (row["delivery_id"], disposition, action))
            self.assertFalse(review["human_confirmed"] or review["resend_approved"])
        self.assertTrue(self.control["isolated"] and self.control["blocked"])
        self.assertFalse(self.report["unreconciled"])
        for evidence, copies in ((None, 0), ("stored", 0), ("rejected", 1), ("stored", 2)):
            self.assertEqual(faults._disposition(evidence, copies), "unresolved")

    def test_snapshot_change_before_submission_stops_delivery(self):
        with TemporaryDirectory() as folder:
            case = faults._Case(Path(folder), "SIM-X", "safe_retry", self.data["T16.0"])
            case.prepare()
            try:
                self.assertTrue(case.lease(0, faults.PRIMARY))
                with case.db:
                    case.db.execute("UPDATE mail SET body=x'00'")
                case.open()
                with self.assertRaises(ValueError):
                    case.start(0, faults.PRIMARY)
                self.assertEqual(case.db.execute("SELECT count(*) FROM attempt").fetchone(), (0,))
            finally:
                case.db.close()


if __name__ == "__main__":
    unittest.main()
