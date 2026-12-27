"""T16.4. Refuse changed cut points, mixed owners, unsafe retries and missing holds."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import context19
import delivery_review
import faults
import withdrawal as drill


class WithdrawalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch("socket.socket", side_effect=AssertionError("network")), \
                patch("subprocess.Popen", side_effect=AssertionError("process")):
            cls.faults = faults._exercise(context19.load(), {})[0]
            cls.expected = delivery_review.run()["withdrawal"]
            cls.result = drill.rehearse(cls.faults, cls.expected)

    def test_inventory_at_four_committed_boundaries(self):
        self.assertEqual(self.result["withdrawal"], self.expected)
        cuts = self.result["checkpoints"]
        self.assertEqual(len(cuts), 4)
        for case, event in drill.CUTS.items():
            row = self.faults["cases"][case]
            tick, = [t for t in row["timeline"] if t["event"] == event]
            self.assertEqual(cuts[row["delivery_id"]], tick)
        self.assertEqual({k for k, v in cuts.items() if v["projection_pending"]},
                         {"SIM-F07-Delivery", "SIM-F10-Delivery"})
        self.assertEqual(sum(r["attempts"] for r in cuts.values()), 3)
        self.assertEqual(sum(r["copies"] for r in cuts.values()), 3)
        self.assertEqual(self.result["pause"], dict(publish_refused=True, claims_refused=4,
                                                     starts_refused=4, restart_matches=True))
        for token in ("@", ".sqlite", "BEGIN:VCALENDAR", str(context19.REPO)):
            self.assertNotIn(token, json.dumps(self.result))

    def test_only_prepared_uses_transport_after_pause(self):
        calls = []
        original = drill._Native.transport

        def counted(case, second):
            calls.append((case.routes.snapshot()[0], case.ref, second))
            original(case, second)

        with patch.object(drill._Native, "transport", counted):
            self.assertEqual(drill.rehearse(self.faults, self.expected), self.result)
        self.assertEqual([row for row in calls if row[0] != "native"], [("legacy", "SIM-F05", 15)])
        self.assertEqual(self.result["resume"], dict(
            future_only=True, duplicate_wakeups=5, legacy_claims_refused=4,
            native_claims_on_future_refused=True, restart_matches=True,
            native_attempts_after_resume=1, native_copies_after_resume=1, pending_after_drain=0))
        for ref in ("SIM-F06-Delivery", "SIM-F07-Delivery"):
            self.assertEqual(self.result["withdrawal"]["settled"][ref], dict(
                owner="native", attempts=1, copies=1, state="unknown", disposition="confirmed_received"))

    def test_claims_and_publication_remain_fenced_after_restart(self):
        with TemporaryDirectory() as folder, closing(drill._Routes(Path(folder))) as routes:
            key = "SIM-F05-Delivery"
            self.assertFalse(routes.resume())
            self.assertEqual(routes.publish(key), "native")
            self.assertTrue(routes.allows(key, "native"))
            routes.pause()
            routes.restart()
            self.assertFalse(routes.allows(key, "native"))
            self.assertIsNone(routes.publish(drill.FUTURE))
            self.assertTrue(routes.resume())
            self.assertEqual(routes.publish(drill.FUTURE), "legacy")
            routes.restart()
            self.assertFalse(routes.resume())
            self.assertEqual(routes.publish(key), "native")
            self.assertFalse(routes.allows(key, "legacy"))
            self.assertTrue(routes.allows(key, "native"))
            self.assertFalse(routes.allows(drill.FUTURE, "native"))
            self.assertTrue(routes.allows(drill.FUTURE, "legacy"))
            self.assertEqual(len(routes.snapshot()[1]), 2)

    def test_changed_checkpoint_or_control_fails_before_new_ledgers(self):
        for change in (lambda r: r.update(kind="target"),
                       lambda r: r["cases"]["SIM-F05"].update(case_id="SIM-F06"),
                       lambda r: r["cases"]["SIM-F06"]["timeline"][3].update(attempts=0),
                       lambda r: r["cases"]["SIM-F07"]["manual_review"].update(resend_approved=True),
                       lambda r: r["cases"]["SIM-F10"].update(snapshot_sha256="0" * 64),
                       lambda r: r["review"]["main"].update(copies=8),
                       lambda r: r["unresolved_control"].update(blocked=False)):
            row = deepcopy(self.faults)
            change(row)
            with patch.object(drill, "_Routes") as routes, self.assertRaises(ValueError):
                drill.rehearse(row, self.expected)
            routes.assert_not_called()

    def test_different_routing_instruction_fails_before_resume(self):
        for change in (lambda r: r.update(live_switch=0),
                       lambda r: r["inventory"]["SIM-F10-Delivery"].update(pending=False),
                       lambda r: r["future"].update({"SIM-F06-Delivery": "legacy"})):
            row = deepcopy(self.expected)
            change(row)
            with patch.object(drill._Routes, "resume") as resume, self.assertRaises(ValueError):
                drill.rehearse(self.faults, row)
            resume.assert_not_called()

    def test_reopened_ledger_drift_cannot_drain(self):
        original = drill._Native.open

        def drift(case):
            original(case)
            if case.routes.snapshot()[0] == "paused":
                with case.db:
                    case.db.execute("UPDATE task SET worker='SIM-Changed'")

        with patch.object(drill._Native, "open", drift), patch.object(drill._Routes, "resume") as resume, \
                self.assertRaises(ValueError):
            drill.rehearse(self.faults, self.expected)
        resume.assert_not_called()

    def test_wrong_owner_on_duplicate_wakeup_cannot_submit(self):
        original = drill._Routes.publish

        def migrate(routes, key):
            if routes.snapshot()[0] == "legacy" and key == "SIM-F05-Delivery":
                with routes.db:
                    routes.db.execute("UPDATE route SET owner='legacy' WHERE id=?", (key,))
            return original(routes, key)

        with patch.object(drill._Routes, "publish", migrate), patch.object(drill._Native, "drain") as drain, \
                self.assertRaises(ValueError):
            drill.rehearse(self.faults, self.expected)
        drain.assert_not_called()

    def test_unchanged_final_total_cannot_hide_a_changed_drain(self):
        original = drill._Native.mark

        def drift(case, second, event):
            original(case, second, event)
            if case.ref == "SIM-F06" and event == "recovery_noop" and second == 119:
                case.timeline[-1]["state"] = "unknown"

        with patch.object(drill._Native, "mark", drift), self.assertRaises(ValueError):
            drill.rehearse(self.faults, self.expected)

    def test_unresolved_control_remains_independent_and_stops_switch(self):
        self.assertEqual(self.result["control"], dict(
            delivery_id="SIM-F13-Delivery", isolated=True, blocked=True, switched=False, attempts=1, copies=0))
        self.assertNotIn("SIM-F13-Delivery", self.result["withdrawal"]["settled"])
        original = drill._Routes.resume

        def bypass(routes):
            with routes.db:
                routes.db.execute("UPDATE route SET blocked=0")
            return original(routes)

        with patch.object(drill._Routes, "resume", bypass), self.assertRaises(ValueError):
            drill.rehearse(self.faults, self.expected)

    def test_settlement_must_match_archived_disposition_exactly(self):
        altered = deepcopy(self.expected)
        altered["settled"]["SIM-F07-Delivery"]["state"] = "accepted"
        with self.assertRaises(ValueError):
            drill.rehearse(self.faults, altered)
