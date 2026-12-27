"""T16.1 offline checks. No bind, SMTP listener or external deployment required."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import ssl
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import context19
import delivery
import delivery_mock as model
import native_delivery


class FirstDelivery(unittest.TestCase):
    def setUp(self):
        self.data = context19.load()
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / delivery.DB

    def test_no_network_or_drift(self):
        with patch("socket.socket", side_effect=AssertionError("offline transport")):
            report = delivery.offline(self.data)
        self.assertEqual(report["trace"], native_delivery.simulation()[1])
        self.assertEqual(report["transport"], "offline")
        self.assertEqual(report["verification"]["status"], "mock_consistent")
        self.assertFalse(report["target_tested"] or report["release_approved"] or report["live_delivery"])
        self.assertNotIn("Mock content", json.dumps(report))
        self.assertNotIn("BEGIN:VCALENDAR", json.dumps(report))
        self.data["T16.0"]["smtp_backend_count"] = 2
        with self.assertRaises(ValueError):
            delivery.offline(self.data)

    def test_relocated_ledger(self):
        expected = delivery._run(self.data, self.root, None)
        with self.assertRaises(FileExistsError):
            delivery._run(self.data, self.root, None)
        restored = self.root / "second"
        shutil.copytree(self.path.parent, restored / "upstream")
        clone = restored / delivery.DB
        digest = sha256(clone.read_bytes()).digest()
        self.assertEqual(delivery.inspect(restored), expected)
        self.assertEqual(sha256(clone.read_bytes()).digest(), digest)
        self.assertEqual(list(clone.parent.iterdir()), [clone])

    def test_mismatches(self):
        delivery._run(self.data, self.root, None)
        original = self.path.read_bytes()
        for statement in (
            "UPDATE interrupted SET pending=0", "UPDATE ledger SET pending=1",
            "UPDATE mail SET php_revision=1", "UPDATE task SET expires=0",
            "UPDATE projection SET state='submitting'", "UPDATE projection SET revision=1",
            "UPDATE task SET worker='SIM-Other'", "UPDATE inbox SET owner='SIM-A'",
            "UPDATE inbox SET body=X'00'", "UPDATE inbox SET ics=X'01'",
            "UPDATE policy SET silent=1", "UPDATE mail SET event_id='SIM-Wrong'",
            "INSERT INTO attempt VALUES ('SIM-Delivery-01',2,'accepted')",
        ):
            with self.subTest(statement=statement):
                with model._open(self.path) as db, db:
                    db.execute(statement)
                with self.assertRaises(ValueError):
                    delivery.inspect(self.root)
                self.path.write_bytes(original)

    def test_mime_bytes_and_header(self):
        for args in (("SIM-Other", delivery.BODY, model.ICS),
                     (delivery.DELIVERY, delivery.BODY + b"\n", model.ICS),
                     (delivery.DELIVERY, delivery.BODY, model.ICS[:-1])):
            with self.assertRaises(ValueError):
                delivery._receive(None, delivery._message(*args))

    def test_submission_rechecks_policy_and_lease(self):
        for sql in ("UPDATE policy SET silent=1", "UPDATE policy SET authorized='SIM-A'",
                    "UPDATE task SET expires=0", "UPDATE mail SET recipient='other@example.test'"):
            with self.subTest(statement=sql), model._open(":memory:") as db:
                db.executescript(model.SCHEMA)
                model._publish(db)
                model._claim(db, self.data["T16.0"])
                with db:
                    db.execute(sql)
                with self.assertRaises(ValueError):
                    delivery._prepare(db, self.data["T16.0"])
                self.assertEqual(db.execute("SELECT count(*) FROM attempt").fetchone(), (0,))

    def test_no_fallback_or_second_attempt(self):
        client = SimpleNamespace(smtps=1465, tls=ssl.create_default_context(), mailbox=lambda *_: {})
        with patch("smtplib.SMTP_SSL", side_effect=ssl.SSLError) as send, patch("smtplib.SMTP") as fallback:
            with self.assertRaises(ssl.SSLError):
                delivery.live(client, self.root)
            send.assert_called_once()
            fallback.assert_not_called()
        with model._open(self.path) as db:
            self.assertEqual(db.execute("SELECT attempt,outcome FROM attempt").fetchall(), [(1, "submitting")])
            self.assertEqual(db.execute("SELECT count(*) FROM inbox").fetchone(), (0,))

    def test_acceptance_precedes_quit_and_readiness_does_not_submit(self):
        client = SimpleNamespace(smtps=1465, tls=ssl.create_default_context(), password="unused")
        with patch("smtplib.SMTP_SSL") as connect:
            smtp = connect.return_value
            smtp.login.return_value = (235, b"ok")
            smtp.noop.return_value = (250, b"ok")
            smtp.sendmail.return_value = {}
            smtp.quit.side_effect = OSError("disconnected")
            delivery.check_listener(client)
            smtp.sendmail.assert_not_called()
            delivery._send(client, b"sample")
            smtp.sendmail.assert_called_once()
            self.assertEqual(smtp.quit.call_count, 2)
            smtp.sendmail.side_effect = OSError("DATA failed")
            with self.assertRaises(OSError):
                delivery._send(client, b"sample")
            self.assertEqual(smtp.quit.call_count, 2)

    def test_requires_certificate_and_hostname_checks(self):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        with patch("smtplib.SMTP_SSL") as send, self.assertRaises(ValueError):
            delivery._send(SimpleNamespace(smtps=1465, tls=ctx), b"")
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
