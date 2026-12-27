"""Offline regression of T17.1 using disposable files and no listener or executable."""
from contextlib import closing, nullcontext
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import context19
import delivery
from lab import Failure
import recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.parent = Path(folder.name).resolve()
        self.root = root = self.parent / "source"
        root.mkdir(mode=0o700)
        for name in ("mail", "mail/.owlmail-meta", "mail/.empty", "control", "config"):
            (root / name).mkdir(mode=0o700)
        for name in (recovery.KEY, "config/settings.json", "config/accounts.yaml", "config/cert.pem",
                     "mail/.owlmail-multiuser"):
            (root / name).write_bytes(b"private-fixture")
        (root / recovery.KEY).chmod(0o600)
        with closing(sqlite3.connect(root / recovery.CONTROL)) as db, db:
            db.execute("CREATE TABLE fixture (id TEXT)")
        self.data = context19.load()
        self.expected = delivery._run(self.data, root, None)
        for index in range(7):
            body = delivery._message(delivery.DELIVERY, delivery.BODY, recovery.ICS) if not index else b"mail"
            (root / "mail" / f"{index}.eml").write_bytes(body)
            (root / "mail/.owlmail-meta" / f"{index}.json").write_bytes(b"{}")
        self.start = Mock(side_effect=nullcontext)
        self.doctor = Mock()

    def exercise(self, observe=lambda client, copy: delivery.inspect(copy)):
        return recovery.live(self.root, self.start, observe, self.doctor, expected=self.expected)

    def test_offline_fixture_bound(self):
        report = recovery.offline(self.data)
        self.assertEqual((report["messages"], report["tracked_copies"]), (7, 1))
        self.assertFalse(report["timing_measured"])
        self.data["T17.0"]["rto_seconds"] += 1
        with self.assertRaises(ValueError):
            recovery.offline(self.data)

    def test_round_trip_and_negative_controls(self):
        original = recovery._manifest(self.root)
        report = self.exercise()
        self.assertEqual(report["snapshot"], self.expected)
        self.assertEqual(report["blocked_controls"], ["missing_control", "missing_key_source",
                                                     "lost_permissions", "attachment_drift", "mixed_checkpoint"])
        self.assertTrue(report["doctor_read_only"] and report["restart_matches"] and report["rollback_matches"])
        self.assertFalse(report["target_tested"] or report["release_approved"])
        self.assertEqual(report["public_gate"], "keep_closed")
        self.assertEqual(report["backup"]["ics_sha256"], self.expected["ics_sha256"])
        self.assertTrue(all(value >= 0 for value in report["timing_ms"].values()))
        self.assertEqual(recovery._manifest(self.root), original)
        self.assertEqual(list(self.parent.iterdir()), [self.root])
        roots = [call.args[0] for call in self.start.call_args_list]
        self.assertEqual([path.name for path in roots], ["restored", "restored", "rollback"])
        self.assertEqual([call.args[0] for call in self.doctor.call_args_list], [roots[0], roots[2]])
        self.assertNotIn(self.root, roots)
        for private in ("private-fixture", str(self.parent)):
            self.assertNotIn(private, json.dumps(report))

    def test_must_stop_and_checkpoint_both_databases(self):
        for name in ("listeners.json", recovery.CONTROL + "-wal", recovery.UPSTREAM + "-journal"):
            with self.subTest(name=name):
                stale = self.root / name
                stale.touch()
                with self.assertRaises(Failure):
                    self.exercise()
                self.assertTrue(stale.exists())
                stale.unlink()
        recovery._change_ledger(self.root / recovery.UPSTREAM)
        with self.assertRaises(ValueError):
            self.exercise()
        self.start.assert_not_called()

    def test_checkpoint_requires_authority_and_original_calendar(self):
        recovery._change_calendar(self.root / "mail/0.eml")
        with self.assertRaisesRegex(Failure, "Calendar bytes"):
            self.exercise()
        control = self.root / recovery.CONTROL
        control.unlink()
        with self.assertRaisesRegex(Failure, "Incomplete"):
            self.exercise()
        self.assertFalse(control.exists())
        self.start.assert_not_called()

    def test_manifest_rejects_links(self):
        for make_link in (os.symlink, os.link):
            with self.subTest(link=make_link):
                link = self.root / "link"
                make_link(self.root / recovery.KEY, link)
                with self.assertRaisesRegex(Failure, "link"):
                    self.exercise()
                link.unlink()
        self.start.assert_not_called()

    def test_no_overwrite_or_changed_backup(self):
        entries = recovery._manifest(self.root)
        vault = self.parent / "archive"
        digest = recovery._backup(self.root, entries, vault)
        with self.assertRaisesRegex(Failure, "new location"):
            recovery._restore(vault, digest, entries, self.root)
        vault.chmod(0o600)
        with self.assertRaisesRegex(Failure, "read-only"):
            recovery._restore(vault, digest, entries, self.parent / "new")
        vault.write_bytes(b"changed")
        vault.chmod(0o400)
        with self.assertRaisesRegex(Failure, "Backup changed"):
            recovery._restore(vault, digest, entries, self.parent / "new")
        self.assertFalse((self.parent / "new").exists())

    def test_read_only_diagnosis(self):
        self.doctor.side_effect = lambda copy: (copy / "mail/.empty").rmdir()
        with self.assertRaisesRegex(Failure, "diagnosis"):
            self.exercise()
        self.start.assert_not_called()

    def test_observation_required_at_each_start(self):
        for index in range(3):
            observe = Mock(side_effect=[self.expected] * index + [{}])
            with self.subTest(index=index), self.assertRaisesRegex(Failure, "observations"):
                self.exercise(observe)
            self.assertEqual(observe.call_count, index + 1)

    def test_stopped_copy_must_keep_hidden_mail_and_upstream(self):
        for path in ("mail/6.eml", recovery.UPSTREAM):
            def change_after_read(client, copy):
                (copy / path).write_bytes(b"changed")
                return self.expected

            with self.subTest(path=path), self.assertRaisesRegex(Failure, "Stored SIM-01"):
                self.exercise(change_after_read)

    def test_recheck_archive_after_last_start(self):
        def change_vault(client, copy):
            if copy.name == "rollback":
                vault = copy.parent / "point.zip"
                vault.chmod(0o600)
                vault.write_bytes(b"changed")
                vault.chmod(0o400)
            return self.expected

        with self.assertRaisesRegex(Failure, "Backup changed"):
            self.exercise(change_vault)
        self.assertEqual(self.start.call_count, 3)

    def test_source_drift_during_restart(self):
        def change_source(client, copy):
            (self.root / "config/settings.json").write_bytes(b"changed")
            return self.expected

        with self.assertRaisesRegex(Failure, "Original"):
            self.exercise(change_source)


if __name__ == "__main__":
    unittest.main()
