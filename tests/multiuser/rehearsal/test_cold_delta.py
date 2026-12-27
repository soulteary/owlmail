"""T17.3 offline delta checks with stopped SQLite fixtures and a single fake SMTP session."""
from contextlib import closing, nullcontext
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic_ns
import unittest
from unittest.mock import Mock, patch

import cold_delta as delta
import context19
import copy_history
import delivery
from lab import Failure
import recovery
from test_route_audit import SCHEMA, bind


class DeltaTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.branch = root / "branch"
        self.storage = root / "delta"
        self.mail = self.branch / "mail"
        self.control = self.branch / recovery.CONTROL
        self.storage.mkdir(mode=0o700)
        self.control.parent.mkdir(parents=True)
        with closing(sqlite3.connect(self.control)) as db, db:
            db.executescript(SCHEMA)
            for alias in ("a", "a2", "b"):
                bind(db, alias)
            db.execute("UPDATE recipient_route SET revision=4, mailbox_id='box-b' WHERE id='a'")
            db.execute("UPDATE recipient_route SET revision=3, state='blocked' WHERE id='b'")
        self.data = context19.load()
        delivery._run(self.data, self.branch, None)
        self.meta = self.mail / ".owlmail-meta"
        self.meta.mkdir(parents=True)
        for label in copy_history.FIRST:
            (self.mail / (label + ".eml")).write_bytes(b"baseline")
            (self.meta / (label + ".json")).write_text(json.dumps({"read": label.endswith("01")}))
        self.restored = copytree(self.branch, root / "restored")
        self.rollback = copytree(self.branch, root / "rollback")
        self.start = Mock(return_value=nullcontext(self))
        self.smtp = Mock()
        self.smtp.sendmail.side_effect = self.deliver
        self.key = "private-id"
        self.owner = "box-b"
        self.attachment = delta.CALENDAR

    def get(self, path, user, **opts):
        if path == "/me/mailbox":
            return dict(mailbox_state="ready", delivery_state="bound",
                        history_state="retained" if user == "a" else "none")
        self.assertEqual((path, user, opts["id"]), ("/emails/{id}", "b", self.key))
        return dict(attachments=[dict(fileName=delta.DELTA + ".ics", generatedFileName="proof.ics")])

    def mailbox(self, user, expected, alias):
        labels = {name for name, owner in copy_history.PERSONAL.items() if owner[-1].lower() == user}
        if self.smtp.sendmail.called and user == "b":
            labels.add(delta.DELTA)
        self.assertEqual(set(expected), labels)
        return {k: dict(id=self.key if k == delta.DELTA else k, read=k.endswith("01")) for k in labels}

    def http(self, method, path, user, status=200, **opts):
        self.assertEqual((method, opts["id"], status), ("GET", self.key, 404 if user == "a" else 200))
        if user == "b":
            return delta.CALENDAR if "attachments" in path else self.wire

    def deliver(self, sender, recipients, wire):
        self.assertEqual(json.loads((self.storage / "intent.json").read_bytes())["outcome"], "submitting")
        self.assertEqual((sender, recipients), ("a2@example.test", ["a@example.test"]))
        self.wire = wire
        (self.mail / (self.key + ".eml")).write_bytes(wire)
        folder = self.mail / self.key
        folder.mkdir()
        (folder / "proof.ics").write_bytes(self.attachment)
        receipt = dict(id=self.key, read=False, smtpTransaction=True, version=4,
                       ownership=dict(mailboxId=self.owner, ingestAccountId="gorge", transactionId="private-route",
                                      routeRevisions=[4], matchedRecipients=recipients),
                       envelope={"from": sender, "to": recipients}, attachments=[dict(
                           storage="local", size=len(delta.CALENDAR), generatedFileName="proof.ics",
                           contentSha256=sha256(delta.CALENDAR).hexdigest())])
        (self.meta / (self.key + ".json")).write_text(json.dumps(receipt))
        return {}

    def capture(self):
        with patch.object(delivery, "_session", return_value=nullcontext(self.smtp)):
            return delta.capture(self.data, self.branch, self.start, self.storage)

    def test_preserved_is_not_user_available(self):
        baseline = recovery._manifest(self.restored)
        start = monotonic_ns()
        record = self.capture()
        self.assertLessEqual(start, record.captured_ns)
        self.assertLessEqual(record.captured_ns, monotonic_ns())
        report = record.reconcile(self.restored, self.rollback)
        self.start.assert_called_once_with(self.branch)
        self.smtp.sendmail.assert_called_once()
        self.assertEqual(report["outcome"], "unknown")
        self.assertEqual((report["missing_copies"], report["missing_attempts"]), (1, 1))
        self.assertEqual(report["automatic_resends"], 0)
        self.assertFalse(report["imported"] or report["user_available"] or report["resend_approved"])
        self.assertTrue(report["captured_offline"] and report["reconciled"])
        self.assertEqual((report["owner_ref"], report["storage_owner_ref"]), ("SIM-Operations", "SIM-Storage"))
        self.assertEqual(report["preserved_files"], 6)
        for folder in (self.restored, self.rollback):
            self.assertEqual(recovery._manifest(folder), baseline)
        for value in ("private-", "box-b", "@example.test", str(self.branch), str(record.captured_ns)):
            self.assertNotIn(value, json.dumps(report))

    def test_only_mock_and_empty_private_storage(self):
        self.data["T17.0"]["rto_seconds"] += 1
        with self.assertRaises(ValueError):
            self.capture()
        self.data = context19.load()
        self.storage.chmod(0o750)
        with self.assertRaises(Failure):
            self.capture()
        self.storage.chmod(0o700)
        (self.storage / "intent.json").touch()
        with self.assertRaises(Failure):
            self.capture()
        self.start.assert_not_called()

    def test_route_and_stopped_state_checked_before_delivery(self):
        active = self.branch / "listeners.json"
        active.touch()
        with self.assertRaises(Failure):
            self.capture()
        active.unlink()
        with closing(sqlite3.connect(self.control)) as db, db:
            db.execute("UPDATE recipient_route SET revision=3 WHERE id='a'")
        with self.assertRaises(Failure):
            self.capture()
        self.start.assert_not_called()

    def test_wrong_owner_keeps_unknown_and_prevents_retry(self):
        self.owner = "box-a"
        with self.assertRaises(Failure):
            self.capture()
        attempt = json.loads((self.storage / "attempt.json").read_bytes())
        self.assertEqual((attempt["attempt"], attempt["outcome"], attempt["retry"]), (1, "unknown", False))
        with self.assertRaises(Failure):
            self.capture()
        self.smtp.sendmail.assert_called_once()

    def test_stored_attachment_must_match_receiver(self):
        self.attachment = b"truncated"
        with self.assertRaises(Failure):
            self.capture()

    def test_each_preserved_file_is_required_and_read_only(self):
        record = self.capture()
        for path in self.storage.iterdir():
            with self.subTest(file=path.name):
                old = path.read_bytes()
                path.chmod(0o600)
                with self.assertRaises(Failure):
                    record.reconcile(self.restored, self.rollback)
                path.write_bytes(old + b"x")
                path.chmod(0o400)
                with self.assertRaises(Failure):
                    record.reconcile(self.restored, self.rollback)
                path.unlink()
                with self.assertRaises(Failure):
                    record.reconcile(self.restored, self.rollback)
                path.write_bytes(old)
                path.chmod(0o400)

    def test_import_and_ledger_changes_block_either_target(self):
        record = self.capture()
        with self.assertRaises(Failure):
            record.reconcile(self.restored, self.restored)
        for folder in (self.restored, self.rollback):
            for rel in ("mail/new.eml", "mail/orphan.ics", "upstream/another-attempt.json",
                        "mail/.owlmail-meta/SIM-Copy-A-01.json"):
                with self.subTest(folder=folder.name, file=rel):
                    path = folder / rel
                    old = path.read_bytes() if path.exists() else None
                    path.write_bytes(b"changed")
                    with self.assertRaises(Failure):
                        record.reconcile(self.restored, self.rollback)
                    if old is None:
                        path.unlink()
                    else:
                        path.write_bytes(old)
        record.reconcile(self.restored, self.rollback)


if __name__ == "__main__":
    unittest.main()
