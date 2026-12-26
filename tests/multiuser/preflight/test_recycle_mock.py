"""Only the two SIM-01 offline checkpoints in temporary directories."""
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from recycle_mock import A, B, NEW, ORIGINAL, OTHER, Blocked, Routes, StaleRecipient


class RouteTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "active"
        self.root.mkdir()
        self.routes = Routes(self.root)
        self.addCleanup(lambda: self.routes.close())
        for addr, owner in ((ORIGINAL, A), (OTHER, B)):
            self.assertIsNone(self.routes.accept(addr))
            self.assertEqual(self.routes.snapshot()[addr]["revision"], 1)
            self.assertEqual(self.routes.bind(addr, owner), "bound")
            self.assertEqual(self.routes.accept(addr), owner)
        self.first = self.routes.snapshot()

    def reopen(self, backup=None):
        self.routes.close()
        if backup:
            shutil.copytree(self.root, self.root.parent / backup)
        self.routes = Routes(self.root, create=False)

    def block(self):
        self.reopen("SIM-Backup-1")
        self.routes.freeze("SIM-Backup-1", {A, B}, checkpoint_sha256="a" * 64)
        for addr in (ORIGINAL, OTHER):
            plan = self.routes.plan("block", addr)
            self.routes.apply(plan, plan["confirmation"])
        self.reopen()

    def transfer(self):
        return self.routes.plan("reassign", ORIGINAL, B, verified=True)

    def test_two_checkpoints_and_stale_recipient(self):
        self.block()
        for addr in (ORIGINAL, OTHER):
            with self.assertRaises(Blocked):
                self.routes.accept(addr)
        self.assertIsNone(self.routes.accept(NEW))
        self.assertEqual(self.routes.bind(NEW, A), "bound")
        self.assertEqual(self.routes.bind(ORIGINAL, B), "conflict")
        self.assertEqual(self.routes.snapshot()[ORIGINAL], dict(self.first[ORIGINAL], state="blocked", revision=3))
        self.reopen("SIM-Backup-2")
        self.routes.freeze("SIM-Backup-2", {A, B}, checkpoint_sha256="b" * 64)
        plan = self.transfer()
        self.routes.apply(plan, plan["confirmation"])
        self.reopen()
        self.assertEqual(self.routes.snapshot()[ORIGINAL], dict(self.first[ORIGINAL], owner=B, revision=4))
        self.assertEqual(self.routes.accept(ORIGINAL), B)
        self.assertEqual(self.routes.accept(NEW), A)
        with self.assertRaises(Blocked):
            self.routes.accept(OTHER)
        with self.assertRaises(StaleRecipient):
            self.routes.accept(ORIGINAL, self.first[ORIGINAL])
        self.assertEqual([(x["action"], x["owner"], x["target"], x["revision"]) for x in self.routes.audit()],
                         [("block", A, A, 3), ("block", B, B, 3), ("reassign", A, B, 4)])
        for suffix, rev in (("1", 2), ("2", 3)):
            backup = Routes(self.root.parent / ("SIM-Backup-" + suffix), create=False)
            try:
                self.assertEqual(backup.snapshot()[ORIGINAL]["revision"], rev)
            finally:
                backup.close()

    def test_offline_only_and_read_only_planning(self):
        with self.assertRaises(ValueError):
            self.routes.plan("block", ORIGINAL)
        self.routes.freeze("SIM-Backup-1", {A, B}, checkpoint_sha256="a" * 64)
        with self.assertRaises(ValueError):
            self.routes.accept(ORIGINAL)
        with self.assertRaises(ValueError):
            self.routes.bind(NEW, A)
        with self.assertRaises(ValueError):
            self.routes.freeze("SIM-Backup-2", {A, B}, checkpoint_sha256="b" * 64)
        self.routes.db.execute("PRAGMA query_only=ON")
        self.assertEqual(self.routes.plan("block", ORIGINAL), self.routes.plan("block", ORIGINAL))
        self.assertEqual(self.routes.snapshot(), self.first)
        self.assertEqual(self.routes.audit(), [])

    def test_plan_must_match_exact_route_and_decision(self):
        self.routes.freeze("SIM-Backup-1", {A, B}, checkpoint_sha256="a" * 64)
        plan = self.routes.plan("block", ORIGINAL)
        for key, value in (("confirmation", "bad"), ("reason", "changed"),
                           ("route_id", self.first[OTHER]["id"]), ("revision", 1)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.routes.apply({**plan, key: value}, plan["confirmation"])
        self.assertEqual(self.routes.snapshot(), self.first)
        self.assertEqual(self.routes.audit(), [])
        self.routes.apply(plan, plan["confirmation"])
        with self.assertRaises(ValueError):
            self.routes.apply(plan, plan["confirmation"])
        # A valid confirmation must also match the current database revision.
        plan = self.routes.plan("block", OTHER)
        with self.routes.db:
            self.routes.db.execute("UPDATE route SET revision=revision+1 WHERE address=?", (OTHER,))
        with self.assertRaisesRegex(ValueError, "Stale route plan"):
            self.routes.apply(plan, plan["confirmation"])
        self.assertEqual(len(self.routes.audit()), 1)

    def test_confirmation_bound_to_backup(self):
        for digest in (None, "a", "x" * 64, "0" * 64):
            with self.subTest(digest=digest), self.assertRaises(ValueError):
                self.routes.freeze("SIM-Backup-1", {A, B}, checkpoint_sha256=digest)
        self.reopen("other-policy")
        first = Routes(self.root.parent / "other-policy", create=False)
        self.addCleanup(first.close)
        first.freeze("SIM-Backup-1", {A, B}, checkpoint_sha256="a" * 64)
        self.routes.freeze("SIM-Backup-1", {A, B}, checkpoint_sha256="b" * 64)
        p, q = first.plan("block", ORIGINAL), self.routes.plan("block", ORIGINAL)
        self.assertNotEqual(p["confirmation"], q["confirmation"])
        for plan in (p, q):
            with self.assertRaises(ValueError):
                self.routes.apply(plan, p["confirmation"])
        self.assertEqual(self.routes.audit(), [])
        a = first.apply(p, p["confirmation"])
        b = self.routes.apply(q, q["confirmation"])
        self.assertNotEqual(a["audit_id"], b["audit_id"])
        self.assertEqual(b["checkpoint_sha256"], "b" * 64)
        # An otherwise valid audit from another policy cannot authorize reassignment.
        with self.routes.db:
            other_audit = first.db.execute("SELECT evidence FROM audit").fetchone()
            self.routes.db.execute("UPDATE audit SET evidence=?", other_audit)
        self.reopen()
        self.routes.freeze("SIM-Backup-2", {A, B}, checkpoint_sha256="c" * 64)
        with self.assertRaisesRegex(ValueError, "block audit"):
            self.transfer()

    def test_block_audit_is_required_even_after_planning(self):
        self.block()
        self.routes.freeze("SIM-Backup-2", {A, B}, checkpoint_sha256="b" * 64)
        plan = self.transfer()
        for sql in ("UPDATE audit SET evidence='{}'", "DELETE FROM audit"):
            with self.routes.db:
                self.routes.db.execute(sql)
            with self.assertRaisesRegex(ValueError, "block audit"):
                self.routes.apply(plan, plan["confirmation"])
            self.assertEqual(self.routes.snapshot()[ORIGINAL]["state"], "blocked")

    def test_reassign_requires_second_backup_verified_owner_and_safe_state(self):
        self.block()
        for controls in ({"backup_ref": "SIM-Backup-1"}, {"subjects": {A}}, {"namespace": "SIM-Other"},
                         {"pending": {A}}, {"pending": {B}}, {"outcome_known": False}):
            self.reopen()
            self.routes.freeze(checkpoint_sha256="b" * 64,
                               **{"backup_ref": "SIM-Backup-2", "subjects": {A, B}, **controls})
            with self.subTest(controls=controls), self.assertRaises(ValueError):
                self.transfer()
        self.reopen()
        self.routes.freeze("SIM-Backup-2", {A, B}, checkpoint_sha256="b" * 64)
        with self.assertRaises(ValueError):
            self.routes.plan("reassign", ORIGINAL, B, verified=False)
        self.assertEqual(len(self.routes.audit()), 2)

    def test_failed_audit_rolls_back_route_update(self):
        self.routes.freeze("SIM-Backup-1", {A, B}, checkpoint_sha256="a" * 64)
        plan = self.routes.plan("block", ORIGINAL)
        self.routes.db.execute("CREATE TRIGGER reject BEFORE INSERT ON audit "
                               "BEGIN SELECT RAISE(ABORT,'no audit'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.routes.apply(plan, plan["confirmation"])
        self.reopen()
        self.assertEqual(self.routes.snapshot(), self.first)
        self.assertEqual(self.routes.audit(), [])


if __name__ == "__main__":
    unittest.main()
