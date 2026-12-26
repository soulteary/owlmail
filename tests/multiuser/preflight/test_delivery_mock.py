"""Offline checks for one simulated SIM-01 notification."""
from hashlib import sha256
import sqlite3
import threading
import unittest
from unittest.mock import patch

import check
import delivery_mock as delivery
import orchard


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.data = check.read(check.HERE / "mock.json")
        self.settings = self.data["T16.0"]
        self.routes = {"a@orchard.test": "SIM-A", "b@orchard.test": "SIM-B"}
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(delivery.SCHEMA)

    def test_consumer_reopens_and_projects_only_once(self):
        threads = []
        claim = delivery._claim

        def observe(db, settings):
            threads.append(threading.get_ident())
            claim(db, settings)

        with patch.object(delivery, "_claim", observe):
            report, payload = delivery.run(self.data, self.routes)
        self.assertEqual(payload.body, b"Mock content for SIM-Copy-B-01")
        self.assertEqual(payload.ics, delivery.ICS)
        self.assertEqual(len(threads), 1)
        self.assertNotEqual(threads[0], threading.get_ident())
        expected = orchard.simulate(self.data)["delivery"]
        self.assertEqual(len(report["record"]), 9)
        self.assertEqual(report["record"], {k: expected[k] for k in report["record"]})
        self.assertEqual((report["owner"], report["copies"], report["attempts"]), ("SIM-B", 1, 1))
        self.assertEqual(report["copy_sha256"], sha256(b"Mock content for SIM-Copy-B-01").hexdigest())
        self.assertIn(b"UID:SIM-Event-01\r\n", delivery.ICS)
        self.assertEqual(report["ics_sha256"], sha256(delivery.ICS).hexdigest())
        self.assertEqual(report["projection_revision"], 2)
        self.assertTrue(report["projection_pending_before"])
        self.assertFalse(report["projection_pending_after"])
        self.assertTrue(report["writeback_only"])
        self.assertFalse(report["live_delivery"])

    def test_only_original_mock_and_verified_routes(self):
        for routes in ({}, {**self.routes, "b@orchard.test": "SIM-A"}):
            with self.assertRaises(ValueError):
                delivery.run(self.data, routes)
        self.data["common"]["run_ref"] = "SIM-02"
        with self.assertRaises(ValueError):
            delivery.run(self.data, self.routes)
        with self.assertRaises(ValueError):
            delivery.run(check.read(check.HERE / "target.example.json"), self.routes)

    def test_invalid_topology_blocks_publication(self):
        for key, bad in (("smtp_backend_count", 2), ("smtp_target_ref", "SIM-Fallback"),
                         ("implicit_tls", False), ("no_external_fallback", False),
                         ("automatic_consumption", False), ("mailer_db_ref", "SIM-Other"),
                         ("persistent_ledger", False), ("result_writeback", False),
                         ("delivery_mode", "legacy")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                delivery._preflight(self.db, {**self.settings, key: bad})

    def test_missing_capability_or_ledger_prevents_publication(self):
        for sql in ("UPDATE policy SET recovery=0", "UPDATE policy SET version=2", "DROP TABLE ledger"):
            with self.subTest(sql=sql):
                with patch.object(delivery, "SCHEMA", delivery.SCHEMA + sql), \
                        patch.object(delivery, "_publish") as send:
                    with self.assertRaises(ValueError):
                        delivery.run(self.data, self.routes)
                    send.assert_not_called()

    def test_failed_outbox_insert_rolls_back_mail(self):
        self.db.execute("CREATE TRIGGER reject BEFORE INSERT ON outbox "
                        "BEGIN SELECT RAISE(ABORT, 'stop'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            delivery._publish(self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM mail").fetchone(), (0,))

    def test_worker_exits_on_producer_rollback(self):
        fail = "CREATE TRIGGER reject BEFORE INSERT ON outbox BEGIN SELECT RAISE(ABORT, 'stop'); END;"
        with patch.object(delivery, "SCHEMA", delivery.SCHEMA + fail), patch.object(delivery, "_claim") as claim:
            with self.assertRaises(ValueError):
                delivery.run(self.data, self.routes)
            claim.assert_not_called()

    def test_lease_has_one_consumer(self):
        delivery._publish(self.db)
        delivery._claim(self.db, self.settings)
        other = dict(self.settings, consumer_ref="SIM-Other")
        with self.assertRaises(ValueError):
            delivery._claim(self.db, other)
        with self.assertRaises(ValueError):
            delivery._submit(self.db, other, self.routes)
        delivery._submit(self.db, self.settings, self.routes)
        with self.assertRaises(ValueError):
            delivery._submit(self.db, self.settings, self.routes)
        self.assertEqual(self.db.execute("SELECT count(*) FROM attempt").fetchone(), (1,))

    def test_recheck_at_submission(self):
        delivery._publish(self.db)
        delivery._claim(self.db, self.settings)
        for change in ("UPDATE policy SET silent=1", "UPDATE policy SET authorized='SIM-A'",
                       "UPDATE task SET expires=0", "UPDATE mail SET recipient='a@other.test'",
                       "UPDATE mail SET sender='SIM-B'"):
            with self.subTest(change=change):
                with self.db:
                    self.db.execute(change)
                with self.assertRaises(ValueError):
                    delivery._submit(self.db, self.settings, self.routes)
                self.assertEqual(self.db.execute("SELECT count(*) FROM attempt").fetchone(), (0,))
                self.assertEqual(self.db.execute("SELECT count(*) FROM inbox").fetchone(), (0,))
                with self.db:
                    self.db.execute("UPDATE policy SET silent=0,authorized='SIM-B'")
                    self.db.execute("UPDATE task SET expires=1e30")
                    self.db.execute("UPDATE mail SET sender='SIM-A',recipient='b@orchard.test'")

    def test_writeback_replay_preserves_newer_revision(self):
        delivery._publish(self.db)
        delivery._claim(self.db, self.settings)
        delivery._submit(self.db, self.settings, self.routes)
        with self.db:
            self.db.execute("UPDATE mail SET php_revision=3")
        self.assertEqual(delivery._project(self.db), 1)
        self.assertEqual(delivery._project(self.db), 0)
        self.assertEqual(self.db.execute("SELECT php_revision FROM mail").fetchone(), (3,))
        self.assertEqual(self.db.execute("SELECT count(*) FROM inbox").fetchone(), (1,))


if __name__ == "__main__":
    unittest.main()
