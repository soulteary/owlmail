"""Independent persistence and transport-boundary checks for the fixed T16.3 model."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import context19
import delivery_mock
import fault_ledger as ledger
import faults_mock as model
import signoff


class FaultLedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.sent = []
        with patch("socket.socket", side_effect=AssertionError("network")), \
             patch("subprocess.Popen", side_effect=AssertionError("process")):
            cls.raw, cls.recovery = ledger.exercise(cls.data, lambda *args: cls.sent.append(args))

    def case(self, name, callback):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        case = ledger._Observed(Path(folder.name).resolve(), name, self.data["T16.0"],
                                self.raw["cases"][name], callback)
        self.addCleanup(lambda: case.db.close() if case.db is not None else None)
        return case

    def test_matches_original_timeline_and_restored_positions(self):
        self.assertEqual(self.raw, model.run(self.data))
        cases = [*self.raw["cases"].values(), self.raw["unresolved_control"]]
        self.assertEqual(sum(len(r["timeline"]) for r in cases), 160)
        self.assertEqual(len(self.recovery), 13)
        self.assertEqual(sum(len(r["reopens"]) for r in self.recovery.values()), 32)
        for row in cases:
            state = self.recovery[row["case_id"]]
            self.assertTrue(state["closed_store_verified"] and state["old_projection_ignored"])
            self.assertEqual(state["timeline_sha256"], signoff._digest(row["timeline"]))
            self.assertEqual(state["isolated_control"], row["case_id"] == "SIM-F13")
            for k in ledger.FIELDS:
                self.assertEqual(row[k], state[k])
        for token in ("@", "BEGIN:VCALENDAR", str(context19.REPO), ".sqlite"):
            self.assertNotIn(token, json.dumps(self.recovery))

    def test_callbacks_are_committed_handoffs_only(self):
        self.assertEqual(len(self.sent), 15)
        self.assertNotIn("SIM-F11", [case for case, *_ in self.sent])
        self.assertEqual(self.sent[-1][0], "SIM-F13")
        self.assertEqual(len({(key, n) for _, n, key, _, _ in self.sent}), 15)
        for case, n, key, body, ics in self.sent:
            record = self.recovery[case]
            step = record["handoffs"][n - 1]
            self.assertEqual((key, body), (record["delivery_id"], (case + "-Event").encode()))
            self.assertEqual(ics, delivery_mock.ICS.replace(b"SIM-Event-01", body))
            self.assertEqual(step["body_sha256"], sha256(body).hexdigest())
            self.assertEqual(step["ics_sha256"], sha256(ics).hexdigest())
            self.assertLess(step["started"], step["lease_until"])

    def test_backoff_takeover_and_inflight_restart(self):
        for ref in ("SIM-F02", "SIM-F03", "SIM-F04"):
            current = self.recovery[ref]
            self.assertEqual(current["reopens"][0]["state"], "retry_wait")
            self.assertEqual([(r["worker"], r["started"]) for r in current["handoffs"]],
                             [(model.PRIMARY, 0), (model.STANDBY, 30)])
        replacement, = self.recovery["SIM-F05"]["handoffs"]
        self.assertEqual((replacement["worker"], replacement["started"]), (model.STANDBY, 15))
        interrupted = self.recovery["SIM-F06"]
        self.assertEqual(interrupted["reopens"][0]["state"], "submitting")
        self.assertEqual((interrupted["attempts"], interrupted["state"]), (1, "unknown"))
        php = self.recovery["SIM-F10"]
        self.assertEqual([(r["projection_pending"], r["projection_revision"]) for r in php["reopens"]],
                         [(True, 0), (True, 0), (False, 2)])
        self.assertEqual(php["attempts"], 1)

    def test_changed_model_or_inventory_stops_before_callback(self):
        submit = Mock()
        with self.assertRaises(ValueError):
            ledger.exercise(dict(self.data, kind="target"), submit)
        with patch.object(model, "run", return_value=dict(self.raw, retry_seconds=1)), \
             self.assertRaises(ValueError):
            ledger.exercise(self.data, submit)
        submit.assert_not_called()

    def test_transport_exception_never_replayed(self):
        submit = Mock(side_effect=RuntimeError("interrupted"))
        case = self.case("safe_retry", submit)
        with self.assertRaises(RuntimeError):
            case.exercise()
        submit.assert_called_once()
        self.assertEqual(case.db.execute("SELECT state FROM ledger").fetchall(), [("submitting",)])
        self.assertEqual(case.db.execute("SELECT count(*) FROM inbox").fetchone(), (0,))

    def test_changed_rows_after_start_cannot_be_submitted(self):
        for statement in ("UPDATE task SET expires=0", "UPDATE mail SET body=x'00'",
                          "UPDATE policy SET authorized='SIM-A'", "UPDATE attempt SET backend='SIM-Other'"):
            with self.subTest(statement=statement):
                submit = Mock()
                case = self.case("safe_retry", submit)
                case.prepare()
                self.assertTrue(case.lease(0, model.PRIMARY))
                self.assertTrue(case.start(0, model.PRIMARY))
                with case.db:
                    case.db.execute(statement)
                with self.assertRaises(ValueError):
                    case.transport(0)
                submit.assert_not_called()

    def test_changed_reopen_state_is_detected(self):
        case = self.case("lease_takeover", Mock())
        case.prepare()
        original = model._Case.open

        def drift(current):
            original(current)
            with current.db:
                current.db.execute("UPDATE ledger SET revision=9")

        with patch.object(model._Case, "open", drift), self.assertRaises(ValueError):
            case.open()

    def test_stale_projection_cannot_mutate_a_receipt(self):
        case = self.case("writeback_interrupted", lambda *_: None)
        original = model._Case.project

        def drift(current, second, revision=None):
            original(current, second, revision)
            if revision == 0:
                with current.db:
                    current.db.execute("DELETE FROM inbox")

        with patch.object(model._Case, "project", drift), self.assertRaises(ValueError):
            case.exercise()
