"""Offline T16.2 regression tests for the event and projection path."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import context19
import calendar_delivery as calendar
import delivery
import identity
import lab
import notifications_mock as model
import policy_matrix
import recovery
import review_decision
import signoff


class CalendarDeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = cls.data = context19.load()
        cls.cfg = data["T16.0"]
        cls.tasks = {"T02.1": identity.offline(data), "T02.2": policy_matrix.offline(data),
                     "T16.1": delivery.offline(data), "T17.1": recovery.offline(data)}
        cls.tasks["T02.3"] = review_decision.review(data, signoff.run(), cls.tasks)
        with TemporaryDirectory() as tmp:
            cls.primary = calendar._reference(data, cls.tasks, Path(tmp).resolve())

    def test_single_policy_and_redacted_receipts(self):
        with patch("socket.socket", side_effect=AssertionError("network")), \
             patch("subprocess.Popen", side_effect=AssertionError("process")):
            result = calendar.offline(self.data, self.tasks)
        self.assertEqual(result["counts"], dict(events=6, notifications=8, ics=8, control_messages=1, control_copies=2))
        self.assertEqual(result["events"], self.primary["events"])
        self.assertEqual(result["review_sha256"], self.tasks["T02.3"]["review_sha256"])
        self.assertEqual(result["first_delivery_sha256"], signoff._digest(self.tasks["T16.1"]))
        self.assertEqual(result["model_sha256"], signoff._digest(self.primary))
        self.assertEqual(result["public_gate"], "keep_closed")
        for key in ("target_tested", "release_approved", "live_delivery"):
            self.assertIs(result[key], False)
        for text in ("@", "Agenda ", "BEGIN:VCALENDAR", "verified-email", "SIM-Event-V", str(context19.REPO)):
            self.assertNotIn(text, json.dumps(result))
        for receipt in result["receipts"]:
            self.assertEqual(receipt["route"], {"SIM-A": "SIM-Route-A2", "SIM-B": "SIM-Route-A"}[receipt["subject"]])
            t = result["traces"][receipt["delivery_id"]]
            self.assertEqual(t["copy_id"], receipt["copy_id"])
            self.assertEqual(t["receipt_id"], receipt["receipt_id"])
            self.assertEqual((t["attempt"], t["projection_revision"]), (1, 2))
            self.assertTrue(t["lease_valid"])
            self.assertIs(t["projection_pending"], False)

    def test_callback_order_and_original_bytes(self):
        seen = []

        def send(item, wire):
            if "run_id" in item:
                self.assertEqual(item, self.primary["control"])
                self.assertEqual(wire, model._mime(item["run_id"]))
                seen.append("control")
            else:
                self.assertEqual(item, self.primary["receipts"][len(seen) - seen.count("login")])
                self.assertEqual(item["copy_sha256"], sha256(wire).hexdigest())
                self.assertEqual(model._inspect(wire, item["event_id"], item["recipient"]), item["ics_sha256"])
                seen.append(item["phase"])
            item.clear()  # Transport bookkeeping cannot mutate the fixture.

        online = calendar.exercise(self.data, self.tasks, send, lambda: seen.append("login"),
                                   lambda: seen.append("after_post"))
        self.assertEqual(seen, ["pre"] * 4 + ["login"] + ["post"] * 4 + ["after_post", "control"])
        self.assertEqual(online, calendar.offline(self.data, self.tasks))

    def test_changed_preconditions_stop_before_any_callback(self):
        callback = Mock()
        for path, value in (
            (("T02.3", "decision", "target"), "signed"),
            (("T02.3", "scope", "simulated_policies"), ["verified-email"]),
            (("T02.3", "scope", "routes", "SIM-Route-A", "owner"), "SIM-A"),
            (("T16.1", "projection_pending_after"), True),
            (("T16.1", "record", "attempt"), 2),
        ):
            modified = deepcopy(self.tasks)
            row = modified
            for k in path[:-1]:
                row = row[k]
            row[path[-1]] = value
            with self.subTest(path=path), self.assertRaises((lab.Failure, ValueError)):
                calendar.exercise(self.data, modified, callback, callback, callback)
        with self.assertRaises(ValueError):
            calendar.exercise(dict(self.data, kind="target"), self.tasks, callback, callback, callback)
        callback.assert_not_called()

    def test_changed_calendar_model_rejected_before_dispatch(self):
        other = deepcopy(self.primary)
        other["receipts"][0]["ics_sha256"] = other["receipts"][1]["ics_sha256"]
        send = Mock()
        with patch.object(model, "_policy", return_value=other), self.assertRaises(ValueError):
            calendar.exercise(self.data, self.tasks, send, send, send)
        send.assert_not_called()

    def test_outbox_rechecks_audience_and_lease(self):
        events, rows = self.primary["events"][:3], self.primary["receipts"][:4]
        for sql in ("UPDATE task SET expires=0", "UPDATE task SET worker='other'",
                    "UPDATE mail SET recipient='unrelated'", "UPDATE mail SET wire=X'00'",
                    "UPDATE ledger SET pending=1", "UPDATE outbox SET relayed=0"):
            with self.subTest(statement=sql), calendar.first._open(":memory:") as db:
                db.executescript(calendar.SCHEMA)
                calendar._publish(db, events, rows)
                calendar._claim(db, self.cfg, rows[0])
                with db:
                    db.execute(sql)
                with self.assertRaises(ValueError):
                    calendar._prepare(db, self.cfg, rows[0])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM attempt").fetchone(), (0,))
        with calendar.first._open(":memory:") as db:
            db.executescript(calendar.SCHEMA)
            with self.assertRaises(ValueError):
                calendar._publish(db, events, rows[:-1])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audience").fetchone(), (0,))

    def test_transport_interruption_never_retries_or_calls_login(self):
        send, checkpoint = Mock(side_effect=OSError("unconfirmed")), Mock()
        with self.assertRaises(OSError):
            calendar.exercise(self.data, self.tasks, send, checkpoint, checkpoint)
        send.assert_called_once()
        checkpoint.assert_not_called()

    def test_post_checkpoint_failure_blocks_control(self):
        send = Mock()
        with self.assertRaises(ValueError):
            calendar.exercise(self.data, self.tasks, send, Mock(), Mock(side_effect=ValueError))
        self.assertEqual(send.call_count, 8)

    def test_reopened_observations_must_match_ledger(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "calendar.sqlite"
            with calendar.first._open(path) as db:
                db.executescript(calendar.SCHEMA)
                calendar._publish(db, self.primary["events"], self.primary["receipts"])
            calendar._consume(path, self.cfg, self.primary["receipts"], Mock())
            original = path.read_bytes()
            for sql in ("DELETE FROM receipt", "UPDATE attempt SET outcome='unknown'",
                        "UPDATE mail SET php_revision=1", "UPDATE task SET finished=0",
                        "UPDATE ledger SET pending=1", "UPDATE receipt SET ics_sha256='other'",
                        "UPDATE receipt SET copy_sha256='other'", "UPDATE audience SET publication_id='wrong'"):
                with self.subTest(statement=sql), calendar.first._open(path) as db:
                    with db:
                        db.execute(sql)
                    with self.assertRaises(ValueError):
                        calendar._traces(db, self.cfg, self.primary)
                path.write_bytes(original)
