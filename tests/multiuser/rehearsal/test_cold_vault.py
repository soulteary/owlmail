"""T17.3. Exercise the cold archive without a process, listener or deployment data."""
from contextlib import closing
from hashlib import sha256
import json
import os
import sqlite3
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import context19
import cold_vault
from lab import Failure
import recovery
import test_recovery


class ColdVaultTests(unittest.TestCase):
    def setUp(self):
        # Reuse the seven-copy T17.1 fixture, including the real local SQLite ledger.
        fixture = test_recovery.RecoveryTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.root, self.parent = fixture.root, fixture.parent
        self.storage = self.parent / "vault"
        self.storage.mkdir(mode=0o700)
        (self.root / recovery.KEY).write_bytes(b"temporary private fixture")
        (self.root / "config/accounts.yaml").write_bytes(b"temporary synthetic account")
        (self.root / "upstream/queue-point.json").write_bytes(b"fixed checkpoint")

    def capture(self):
        return cold_vault.capture(self.root, self.storage)

    def test_separate_materials_and_redacted_inventory(self):
        source = recovery._manifest(self.root)
        vault = self.capture()
        vault.restore(self.parent / "restored")
        report = vault.summary()
        self.assertTrue(report["source_unchanged"] and report["backup_unchanged"]
                        and report["separate_materials"] and report["local_owner_and_modes_match"])
        self.assertEqual(report["files"], report["archive_files"] + report["materials_files"])
        self.assertEqual((report["database_count"], report["materials_files"]), (2, 2))
        self.assertEqual((report["mail_files"], report["metadata_files"]), (7, 7))
        self.assertEqual(report["bytes"], sum(row.size or 0 for row in source.values()))
        archive = self.storage / "checkpoint.zip"
        self.assertEqual(sha256(archive.read_bytes()).hexdigest(), report["archive_sha256"])
        with ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(z.namelist()), report["archive_files"])
            self.assertIn("upstream/queue-point.json", z.namelist())
            self.assertIn("mail/.owlmail-multiuser", z.namelist())
            self.assertIn("mail/.owlmail-meta/1.json", z.namelist())
            for name in (recovery.KEY, "config/accounts.yaml"):
                self.assertNotIn(name, z.namelist())
                self.assertNotIn((self.root / name).read_bytes(), archive.read_bytes())
                self.assertNotIn(source[name].digest.hex(), json.dumps(report))
        for token in ("private fixture", "synthetic account", str(self.parent), "accounts.yaml", "key.pem", "@"):
            self.assertNotIn(token, json.dumps(report))

    def test_three_restores_from_same_archive_with_no_shared_files(self):
        vault = self.capture()
        original = recovery._manifest(self.root)
        copies = [self.parent / name for name in ("post-checkpoint", "recovery", "rollback")]
        for copy in copies:
            vault.restore(copy)
            self.assertEqual(original, recovery._manifest(copy))
            self.assertTrue((copy / "mail/.empty").is_dir())
            (copy / "mail/6.eml").write_bytes(copy.name.encode())
        for name in ("mail/6.eml", recovery.KEY, recovery.CONTROL, recovery.UPSTREAM):
            self.assertEqual(len({(path / name).stat().st_ino for path in [self.root, *copies]}), 4)
        for copy in copies:
            self.assertEqual((copy / "mail/6.eml").read_bytes(), copy.name.encode())
        vault.verify()

    def test_independent_controls_preserve_every_good_copy(self):
        vault = self.capture()
        good = self.parent / "accepted"
        vault.restore(good)
        before = recovery._manifest(good)
        paths = set(self.parent.iterdir())
        self.assertEqual(vault.controls(), ["missing_control", "missing_key_source", "lost_permissions",
                                            "attachment_drift", "mixed_checkpoint"])
        self.assertEqual(before, recovery._manifest(good))
        self.assertEqual(paths, set(self.parent.iterdir()))
        vault.verify()

    def test_checkpoint_rejects_active_database_or_ingress(self):
        for name in ("listeners.json", recovery.CONTROL + "-wal", recovery.CONTROL + "-shm",
                     recovery.UPSTREAM + "-journal", recovery.UPSTREAM + "-wal"):
            with self.subTest(name=name):
                path = self.root / name
                path.touch()
                with self.assertRaises(Failure):
                    self.capture()
                path.unlink()
        self.assertFalse(list(self.storage.iterdir()))

    def test_foreign_key_mismatch_is_not_an_integrity_pass(self):
        with closing(sqlite3.connect(self.root / recovery.CONTROL)) as db, db:
            db.executescript("""
                PRAGMA foreign_keys=OFF;
                CREATE TABLE wrong(id TEXT REFERENCES fixture(id));
                CREATE UNIQUE INDEX by_id ON fixture(id);
                INSERT INTO wrong VALUES ('orphan');
            """)
        with self.assertRaisesRegex(Failure, "relationships"):
            self.capture()
        self.assertFalse(list(self.storage.iterdir()))

    def test_overlapping_nonempty_or_insufficiently_private_storage(self):
        nested = self.root / "nested"
        nested.mkdir(mode=0o700)
        with self.assertRaises(Failure):
            cold_vault.capture(self.root, nested)
        for kind in ("public", "existing"):
            with self.subTest(kind=kind):
                if kind == "public":
                    self.storage.chmod(0o755)
                else:
                    self.storage.chmod(0o700)
                    (self.storage / "existing").touch()
                with self.assertRaises(Failure):
                    self.capture()
        self.assertEqual(list(self.storage.iterdir()), [self.storage / "existing"])

    def test_links_and_aliases_cannot_replace_a_source_or_prior_restore(self):
        link = self.root / "alias"
        for make_link in (os.symlink, os.link):
            make_link(self.root / "config/settings.json", link)
            with self.assertRaises(Failure):
                self.capture()
            link.unlink()
        vault = self.capture()
        first = self.parent / "first"
        vault.restore(first)
        alias = self.parent / "other"
        alias.symlink_to(first)
        empty = self.parent / "empty"
        empty.mkdir()
        for target in (self.root, self.storage / "new", self.root / "new", first, alias / "nested", empty):
            with self.subTest(target=target), self.assertRaises(Failure):
                vault.restore(target)
        self.assertFalse((first / "nested").exists())
        vault.verify()

    def test_reject_source_drift_and_read_only_archive_or_material_changes_before_restore(self):
        vault = self.capture()
        destination = self.parent / "new"
        for path in (self.root / "mail/.owlmail-meta/6.json", self.storage / "checkpoint.zip",
                     self.storage / "materials/tls", self.storage / "materials/account"):
            with self.subTest(name=path.name):
                mode = path.stat().st_mode
                original = path.read_bytes()
                path.chmod(0o600)
                path.write_bytes(original + b"changed")
                path.chmod(mode)
                with self.assertRaises(Failure):
                    vault.restore(destination)
                self.assertFalse(destination.exists())
                path.chmod(0o600)
                path.write_bytes(original)
                path.chmod(mode)
                vault.verify()
        (self.storage / "checkpoint.zip").chmod(0o600)
        with self.assertRaises(Failure):
            vault.verify()

    def test_drift_between_initial_inventory_and_copy_is_rejected(self):
        original = ZipFile.writestr
        target = self.root / "mail/6.eml"

        def write(archive, name, payload):
            if name == "mail/6.eml":
                target.write_bytes(b"moving source")
            return original(archive, name, payload)
        with patch.object(ZipFile, "writestr", write), self.assertRaises(Failure):
            self.capture()

    def test_damaged_control_must_actually_be_detected(self):
        vault = self.capture()
        with patch.object(recovery, "_change_calendar", return_value=None), self.assertRaises(Failure):
            vault.controls()
        with patch.object(recovery, "_change_ledger", return_value=None), self.assertRaises(Failure):
            vault.controls()
        vault.verify()
