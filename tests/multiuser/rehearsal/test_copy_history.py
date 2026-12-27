"""Exercise copy reconciliation with local SQLite, MIME and disposable files."""
from contextlib import closing
from email.message import EmailMessage
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import context19
import copy_history as copies
import delivery
import lab
import signoff
from verify import manifest

SCHEMA = """
CREATE TABLE mailbox(id, state, owner_identity_id, merged_into_id, retired_at);
CREATE TABLE identity(id, namespace, subject, personal_mailbox_id);
CREATE TABLE recipient_route(id, namespace, address, mailbox_id, state, revision);
CREATE TABLE binding_audit(route_id, source_id, evidence, revision);
CREATE TABLE merge_journal(id);
"""
PAST = "SIM-Past-A"
A1 = "SIM-Copy-A-01"


class CopyTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "source"
        self.mail = self.root / "mail"
        self.meta = self.mail / ".owlmail-meta"
        self.meta.mkdir(parents=True)
        (self.root / "control").mkdir()
        self.db = sqlite3.connect(self.root / "control/control.sqlite")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        self.history = copies.CopyHistory(signoff.run()["ownership"]["copies"])
        self.visible = {}
        self.keys = {k: "private-" + str(i) for i, k in enumerate(copies.COPIES)}

    def _write(self, label):
        alias = copies.COPIES[label].split("@")[0]
        recipient = alias + "@example.test"
        key = self.keys[label]
        calendar = label == delivery.model.COPY
        if calendar:
            raw = delivery._message(delivery.DELIVERY, delivery.BODY, delivery.model.ICS)
            sender = delivery.SENDER
        else:
            sender = "sender@example.test"
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = sender, recipient, label
            msg.set_content(("Mock content for " + label).encode(), maintype="text", subtype="plain", cte="base64")
            raw = msg.as_bytes()
        if label.startswith("SIM-Past"):
            box, rev = "waiting-" + alias, 1
            with self.db:
                self.db.execute("INSERT INTO mailbox VALUES (?,'pending',NULL,NULL,NULL)", (box,))
                self.db.execute("INSERT INTO recipient_route VALUES (?,'main',?,?,'pending',1)",
                                (alias, recipient, box))
        else:
            self.visible[label] = key
            box = "box-" + label.split("-")[2].lower()
            rev = 4 if label == "SIM-Copy-B-02" else 2
        metadata = dict(id=key, version=4, smtpTransaction=True, envelope=dict(to=[recipient], **{"from": sender}),
                        ownership=dict(mailboxId=box, matchedRecipients=[recipient], routeRevisions=[rev],
                                       ingestAccountId="gorge", transactionId="tx-" + key))
        if calendar:
            ics = delivery.model.ICS
            metadata["attachments"] = [dict(size=len(ics), contentSha256=sha256(ics).hexdigest())]
        (self.mail / (key + ".eml")).write_bytes(raw)
        (self.meta / (key + ".json")).write_text(json.dumps(metadata))

    def _advance(self, stage):
        for label in copies.ARRIVALS[stage]:
            self._write(label)
        if stage in ("first_login", "rotated"):
            with self.db:
                for alias in (("a", "b") if stage == "first_login" else ("a2",)):
                    user = alias[0]
                    box = "box-" + user
                    if stage == "first_login":
                        self.db.execute("INSERT INTO identity VALUES (?,'main',?,?)", (user, "local-" + user, box))
                        self.db.execute("INSERT INTO mailbox VALUES (?,'personal',?,NULL,NULL)", (box, user))
                    self.db.execute("UPDATE recipient_route SET mailbox_id=?,state='bound',revision=2 WHERE id=?",
                                    (box, alias))
                    self.db.execute("INSERT INTO binding_audit VALUES (?,?,'trusted_login',2)",
                                    (alias, "waiting-" + alias))
        self.history.check(self.root, stage, self.visible)

    def _complete(self):
        for stage in copies.ARRIVALS:
            self._advance(stage)

    def test_only_the_original_explicit_history(self):
        ref = signoff.run()["ownership"]["copies"]
        ref[PAST]["reopened"] = "SIM-B"
        with self.assertRaises(lab.Failure):
            copies.CopyHistory(ref)

    def test_round_trip_and_redaction(self):
        self._complete()
        before = manifest(self.root)
        report = self.history.verify(self.root)
        relocated = self.root.parent / "restore"
        shutil.copytree(self.root, relocated)
        self.assertEqual(report, self.history.verify(relocated))
        self.assertEqual(before, manifest(relocated))
        self.assertEqual(before, manifest(self.root))
        self.assertEqual(report["copies"]["SIM-Copy-B-02"]["revision"], 4)
        self.assertEqual(report["copies"][A1]["revision"], 2)
        self.assertEqual(report["stages"]["pending"]["pending"], 2)
        self.assertEqual(report["stages"]["pending_a2"]["pending"], 1)
        self.assertEqual(report["stages"]["restart"]["isolated"], 3)
        self.assertEqual(report["stages"]["restart"]["visible"], {"SIM-A": 2, "SIM-B": 2})
        for marker in ("private-", "@", "waiting-", "Mock content", "BEGIN:VCALENDAR", str(self.root)):
            self.assertNotIn(marker, json.dumps(report))
        self.history.ids().clear()
        self.assertEqual(self.history.ids(), self.keys)

    def test_incomplete_and_out_of_order(self):
        with self.assertRaises(lab.Failure):
            self.history.verify(self.root)
        with self.assertRaises(lab.Failure):
            self._advance("first_restart")
        self._advance("pending")
        with self.assertRaises(lab.Failure):
            self.history.check(self.root, "pending", {})

    def test_pending_visible_in_api(self):
        self.visible[PAST] = self.keys[PAST]
        with self.assertRaises(lab.Failure):
            self._advance("pending")

    def test_identity_and_pending_origin_drift(self):
        self._complete()
        for index, statement in enumerate((
            "UPDATE identity SET personal_mailbox_id='wrong' WHERE subject='local-a'",
            "UPDATE binding_audit SET source_id='waiting-b' WHERE route_id='a'",
            "UPDATE mailbox SET retired_at=1 WHERE id='waiting-a2'",
            "INSERT INTO merge_journal VALUES ('pending')",
        )):
            with self.subTest(statement=statement):
                copy = self.root.parent / ("changed-" + str(index))
                shutil.copytree(self.root, copy)
                with closing(sqlite3.connect(copy / "control/control.sqlite")) as db, db:
                    db.execute(statement)
                with self.assertRaises(lab.Failure):
                    self.history.verify(copy)

    def test_committed_wal_and_stopped_only_verification(self):
        self.assertEqual(self.db.execute("PRAGMA journal_mode=WAL").fetchone(), ("wal",))
        (self.root / "listeners.json").touch()
        self._complete()
        with self.assertRaises(lab.Failure):
            self.history.verify(self.root)
        (self.root / "listeners.json").unlink()
        with self.assertRaises(lab.Failure):
            self.history.verify(self.root)

    def test_pending_raw_bytes_cannot_drift_even_with_same_decoded_body(self):
        self._complete()
        path = self.mail / (self.keys[PAST] + ".eml")
        path.write_bytes(b"X-Sample: drift\r\n" + path.read_bytes())
        with self.assertRaises(lab.Failure):
            self.history.verify(self.root)

    def test_metadata_and_ingress_revision_drift(self):
        self._complete()
        for label, section, field, value in (
            (PAST, "ownership", "mailboxId", "waiting-b"),
            (PAST, "ownership", "routeRevisions", [True]),
            (A1, "ownership", "routeRevisions", [4]),
            (A1, "ownership", "transactionId", "another"),
            (A1, "envelope", "host", "changed"),
            (A1, "envelope", "to", ["different@example.test"]),
            (delivery.model.COPY, "attachments", 0, dict(size=0, contentSha256="0" * 64)),
        ):
            path = self.meta / (self.keys[label] + ".json")
            original = path.read_bytes()
            meta = json.loads(original)
            meta[section][field] = value
            path.write_text(json.dumps(meta))
            with self.subTest(field=field), self.assertRaises(lab.Failure):
                self.history.verify(self.root)
            path.write_bytes(original)

    def test_replaced_pending_id_with_consistent_metadata(self):
        self._complete()
        key = self.keys[PAST]
        (self.mail / (key + ".eml")).rename(self.mail / "new.eml")
        path = self.meta / (key + ".json")
        data = json.loads(path.read_bytes())
        data["id"] = "new"
        path.rename(self.meta / "new.json")
        (self.meta / "new.json").write_text(json.dumps(data))
        with self.assertRaises(lab.Failure):
            self.history.verify(self.root)


if __name__ == "__main__":
    unittest.main()
