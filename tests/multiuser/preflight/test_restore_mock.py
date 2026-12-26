"""Checks confined to new synthetic T17.3 directories."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import check
import restore_mock as mock


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.data = check.read(check.HERE / "mock.json")
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source, self.vault = self.root / "source", self.root / "vault"
        self.state = mock.rehearsal_state(self.data)
        self.samples = mock._samples(self.state)
        self.expected = mock._seed(self.source, self.data, self.state, self.samples)
        self.files = mock._manifest(self.source)

    def test_rehearsal_only(self):
        result = mock.run(self.data)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(result["checkpoint"]["state_sha256"], mock._hash(mock._json(self.state)))
        self.assertEqual(result["checkpoint"]["ics_sha256"], mock._hash(mock.ICS))
        self.assertTrue(result["restart_matches"] and result["rollback_matches"])
        self.assertFalse(any(result[k] for k in ("ingress_open", "target_tested", "release_approved", "timing_measured")))
        info = result["recovery"]
        self.assertEqual((result["backup"]["initial_copies"], len(info["copies"])), (12, 11))
        self.assertEqual([info[k] for k in ("retained", "pending", "deferred")], [3, 1, 1])
        for person, other in ((mock.A, mock.B), (mock.B, mock.A)):
            self.assertEqual(len(info["visible"][person]), 3)
            self.assertTrue(set(info["visible"][person]).isdisjoint(info["visible"][other]))
        for key in info["deleted"]:
            self.assertNotIn(key, info["copies"])
        self.assertEqual(info["remaining"], {mock.A: 0, mock.B: 1})
        self.assertEqual(result["rollback"]["outcome"], "unknown")
        self.assertFalse(result["rollback"]["imported"] or result["rollback"]["automatic_resends"])
        self.assertEqual(len(result["blocked_controls"]), 5)
        self.assertTrue(set(result["blocked_controls"]) <= {a["reason"] for a in result["alerts"]})
        self.assertEqual([result["timing"][k] for k in ("base_only_gap_seconds", "rpo_seconds", "rto_seconds")],
                         [60, 0, 720])

    def test_inventory_and_quiescence(self):
        self.data["common"]["run_ref"] = "SIM-Other"
        with self.assertRaises(ValueError):
            mock.run(self.data)
        for overrides in (dict(steps=mock.STOP[::-1]), dict(writers=1)):
            with self.assertRaises(ValueError):
                mock._freeze(self.source, **overrides)
        with mock._connect(self.source, "rw") as writer:
            writer.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(ValueError, "quiescent"):
                mock._freeze(self.source)
        (self.source / mock.META).write_bytes(b"drift")
        with self.assertRaises(ValueError):
            mock._backup(self.source, self.vault, self.files)
        self.assertFalse(self.vault.exists())

    def test_archive_or_destination_drift(self):
        digest = mock._backup(self.source, self.vault, self.files)
        with self.assertRaises(ValueError):
            mock._restore(self.vault, digest, self.files, self.source)
        self.vault.chmod(0o600)
        self.vault.write_bytes(b"changed")
        self.vault.chmod(0o400)
        with self.assertRaises(ValueError):
            mock._restore(self.vault, digest, self.files, self.root / "restore")
        self.assertFalse((self.root / "restore").exists())

    def test_recheck_graph_before_applying_journals(self):
        with mock._connect(self.source, "rw") as db, db:
            control = json.loads(db.execute("SELECT payload FROM control").fetchone()[0])
            control["routes"][mock.ORIGINAL] = [mock.A, 2]
            db.execute("UPDATE control SET payload=?", (mock._json(control),))
        with self.assertRaisesRegex(ValueError, "routes"):
            mock._restart(self.source, self.expected, self.samples, self.state)
        self.assertTrue((self.source / mock.STAGE).exists())

    def test_key_content_or_mode_drift(self):
        digest = mock._backup(self.source, self.vault, self.files)
        for i, key in enumerate((mock.CALENDAR, mock.STAGE, mock.META, mock.KEY, mock.MAIL + "/.deleted")):
            copy = self.root / str(i)
            mock._restore(self.vault, digest, self.files, copy)
            (copy / key).write_bytes(b"drift")
            with self.subTest(key=key), self.assertRaises(ValueError):
                mock._restart(copy, self.expected, self.samples, self.state)
        (self.source / mock.MAIL).chmod(0o750)
        with self.assertRaisesRegex(ValueError, "permissions"):
            mock._manifest(self.source)

    def test_delta_gap_drift_duplicate_and_stale_directory(self):
        _, info = mock._restart(self.source, self.expected, self.samples, self.state)
        for case in ("missing", "extra", "content", "directory"):
            folder = self.root / case
            digest = mock._delta(folder)
            if case == "missing":
                (folder / "attempt.json").unlink()
            elif case == "extra":
                mock._write(folder / "extra.eml", b"extra")
            else:
                path = folder / ("directory.json" if case == "directory" else mock.DELTA + ".eml")
                path.chmod(0o600)
                path.write_bytes(b"{}")
                path.chmod(0o400)
            with self.subTest(case=case), self.assertRaises(ValueError):
                mock._reconcile(folder, self.source, digest, info)
        self.assertFalse((self.source / "SIM-Meta/attempt.json").exists())

    def test_scripted_time_limits(self):
        row = self.data["T17.0"]
        receipt = dict(reconciled=True, delta_copies=1, delta_attempts=1, captured_seconds=180)
        mock._clock(row, receipt, accepted=1080, end=1800)
        for changed in (dict(receipt, reconciled=False), dict(receipt, captured_seconds=179)):
            with self.assertRaises(ValueError):
                mock._clock(row, changed)
        for times in (dict(accepted=1081, end=1150), dict(end=1801)):
            with self.assertRaises(ValueError):
                mock._clock(row, receipt, **times)
