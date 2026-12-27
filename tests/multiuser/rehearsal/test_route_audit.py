"""T02.2 route checkpoints on private SQLite fixtures. No CLI process or network."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import route_audit as route
from lab import Failure


SCHEMA = """
CREATE TABLE identity(subject, id, personal_mailbox_id, namespace);
CREATE TABLE mailbox(id, owner_identity_id, state, retired_at);
CREATE TABLE recipient_route(id, namespace, address, mailbox_id, state, revision);
CREATE TABLE binding_audit(id, identity_id, route_id, source_id, target_id, revision, evidence);
CREATE TABLE merge_journal(id);
"""


def bind(db, alias):
    user = alias[0]
    if alias == user:
        db.execute("INSERT INTO identity VALUES(?,?,?,'main')", ("local-" + user, "id-" + user, "box-" + user))
        db.execute("INSERT INTO mailbox VALUES(?,?,'personal',NULL)", ("box-" + user, "id-" + user))
    db.execute("INSERT INTO recipient_route VALUES(?,'main',?,?,'bound',2)",
               (alias, alias + "@example.test", "box-" + user))
    db.execute("INSERT INTO binding_audit VALUES(?,?,?,?,?,2,'trusted_login')",
               ("first-" + alias, "id-" + user, alias, "old-" + alias, "box-" + user))


def conflict(db, alias, claimant, ref):
    db.execute("""INSERT INTO binding_audit
                  SELECT ?,?,id,mailbox_id,?,revision,'trusted_login_conflict' FROM recipient_route WHERE id=?""",
               (ref, "id-" + claimant, "box-" + claimant, alias))


def command(binary, root, alias, options=(), *, refusal=None):
    """Supply the CLI side only. The checker must read the independent SQLite rows."""
    if refusal:
        return
    current = route._read(root).routes[alias]
    if not options:
        return current
    action = options[1]
    user = "b" if action == "reassign" else alias
    rev = 4 if action == "reassign" else 3
    reason = options[options.index("-reason") + 1]
    token = ("f" if action == "reassign" else alias) * 64
    plan = dict(version=1, current=current, action=action, applied=False, confirm_plan=token,
                next_revision=rev, target_mailbox_id="box-" + user, target_subject="local-" + user, reason=reason)
    if "-apply" not in options:
        return plan
    if "-offline" not in options or options[-1] != token:
        raise AssertionError("Missing offline confirmation")
    evidence = dict(kind="operator_route_" + action, version=1, plan_hash=token, reason=reason)
    aid = "audit-" + action + alias
    with closing(sqlite3.connect(root / "control/control.sqlite")) as db, db:
        db.execute("INSERT INTO binding_audit VALUES(?,?,?,?,?,?,?)",
                   (aid, "id-" + user, alias, current["mailbox_id"], "box-" + user, rev, json.dumps(evidence)))
        db.execute("UPDATE recipient_route SET state=?, mailbox_id=?, revision=? WHERE id=?",
                   ("bound" if rev == 4 else "blocked", "box-" + user, rev, alias))
    return dict(plan, applied=True, audit_id=aid)


class RouteAuditTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "installation"
        self.root.mkdir()
        for name in ("control", "mail", "upstream"):
            (self.root / name).mkdir()
        self.path = self.root / "control/control.sqlite"
        (self.root / "upstream/metamta.sqlite").write_bytes(b"fixture")
        for i in range(4):
            (self.root / "mail" / f"{i}.eml").write_bytes(b"private")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(SCHEMA)
            bind(db, "a")
            bind(db, "b")
        self.audit = route.RouteAudit("dummy", self.root)

    def finish(self):
        with patch.object(route, "_invoke", command):
            self.audit.block()
            (self.root / "mail/4.eml").write_bytes(b"private")
            with closing(sqlite3.connect(self.path)) as db, db:
                bind(db, "a2")
                conflict(db, "a", "a", 1)
                conflict(db, "b", "b", 2)
                conflict(db, "a", "b", 3)
            self.audit.reassign()
        with closing(sqlite3.connect(self.path)) as db, db:
            conflict(db, "a", "a", 4)
            conflict(db, "b", "b", 5)
            conflict(db, "a", "a", 6)

    def test_restored_checkpoint_matches_and_is_redacted(self):
        self.finish()
        result = self.audit.verify(self.root)
        clone = self.root.parent / "relocated"
        shutil.copytree(self.root, clone)
        self.assertEqual(self.audit.verify(clone), result)
        self.assertEqual(result["operator_records"], 3)
        self.assertEqual([x["revision"] for x in result["actions"]], [3, 3, 4])
        self.assertEqual([x["operator_records"] for x in result["checkpoints"].values()], [0, 2])
        self.assertEqual(result["routes"]["SIM-Route-A"], dict(owner="SIM-B", state="bound", revision=4))
        self.assertEqual(result["routes"]["SIM-Route-B"]["state"], "blocked")
        self.assertEqual(result["routes"]["SIM-Route-A2"]["owner"], "SIM-A")
        for secret in ("@", "local-", "audit-", "box-", "a" * 64, str(self.root)):
            self.assertNotIn(secret, json.dumps(result))

    def test_checkpoint_requires_both_writers_stopped(self):
        with patch.object(route, "_invoke") as cli:
            for name in ("listeners.json", "listeners.json.lock", "control/control.sqlite-wal",
                         "upstream/metamta.sqlite-journal"):
                path = self.root / name
                path.touch()
                with self.subTest(name=name), self.assertRaises(Failure):
                    self.audit.block()
                path.unlink()
            cli.assert_not_called()
        with self.assertRaises(Failure):
            self.audit.reassign()

    def test_reject_plan_drift_before_apply(self):
        def drift(*args, **kwargs):
            value = command(*args, **kwargs)
            if value and "confirm_plan" in value:
                value["target_mailbox_id"] = "box-b"
            return value

        before = self.path.read_bytes()
        with patch.object(route, "_invoke", drift), self.assertRaises(Failure):
            self.audit.block()
        self.assertEqual(self.path.read_bytes(), before)

    def test_reconcile_cli_with_durable_evidence(self):
        def mismatch(*args, **kwargs):
            value = command(*args, **kwargs)
            if value and value.get("applied"):
                value["audit_id"] = "missing"
            return value

        with patch.object(route, "_invoke", mismatch), self.assertRaises(Failure):
            self.audit.block()

    def test_detect_identity_route_and_audit_drift_after_restart(self):
        self.finish()
        original = self.path.read_bytes()
        for sql in ("UPDATE recipient_route SET revision=3 WHERE id='a'",
                    "UPDATE recipient_route SET mailbox_id='box-a' WHERE id='a'",
                    "UPDATE binding_audit SET identity_id='id-b' WHERE id='first-a'",
                    "UPDATE binding_audit SET source_id='box-b' WHERE id='audit-reassigna'",
                    "UPDATE binding_audit SET target_id='box-a' WHERE id='audit-reassigna'",
                    "UPDATE binding_audit SET evidence='{}' WHERE id='audit-blockb'",
                    "DELETE FROM binding_audit WHERE id='audit-reassigna'",
                    "DELETE FROM binding_audit WHERE id=5",
                    "INSERT INTO binding_audit SELECT * FROM binding_audit WHERE id='audit-blocka'"):
            with self.subTest(sql=sql):
                with closing(sqlite3.connect(self.path)) as db, db:
                    db.execute(sql)
                with self.assertRaises(Failure):
                    self.audit.verify(self.root)
                self.path.write_bytes(original)

    def test_detect_stale_or_altered_backups(self):
        self.finish()
        for name in ("before_block", "before_reassign"):
            path = self.root.parent / name / "mail/0.eml"
            original = path.read_bytes()
            path.write_bytes(b"changed")
            with self.subTest(name=name), self.assertRaises(Failure):
                self.audit.verify(self.root)
            path.write_bytes(original)

    def test_refusal_requires_specific_error_and_no_success_payload(self):
        for status, out, err in ((0, b"", b"reason"), (1, b"", b"unrelated"), (1, b"{}", b"reason")):
            response = CompletedProcess([], status, out, err)
            with patch("subprocess.run", return_value=response), self.assertRaises(Failure):
                route._invoke("dummy", self.root, "a", refusal=b"reason")


if __name__ == "__main__":
    unittest.main()
