"""Temporary synthetic files only. No target inventory or service is required."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import check
from delivery_mock import ICS, Payload
from orchard import rehearsal_state
import recovery_mock as mock


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.data = check.read(check.HERE / "mock.json")
        self.state = rehearsal_state(self.data)
        self.payload = Payload(b"Mock content for SIM-Copy-B-01", ICS)
        self.row = self.data["T17.0"]
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_roundtrip(self):
        expected = sha256(json.dumps(self.state, sort_keys=True).encode()).hexdigest()
        report = mock.run(self.data, self.state, self.payload)
        self.assertEqual((report["messages"], report["tracked_copies"]), (7, 1))
        self.assertTrue(report["restart_matches"] and report["rollback_matches"])
        self.assertEqual(report["backup"]["files"], 9)
        self.assertEqual(report["backup"]["ics_sha256"], sha256(ICS).hexdigest())
        self.assertEqual(report["backup"]["restored_state_sha256"], expected)
        self.assertFalse(report["artifacts"]["published"] or report["timing_measured"])
        self.assertEqual(report["timing"]["rto_seconds"], 600)
        self.assertEqual(report["timing"]["freeze_seconds"], 840)
        self.assertEqual(report, mock.run(self.data, self.state, self.payload))

    def test_received_bytes_must_match_before_backup(self):
        for field in ("body", "ics"):
            altered = self.payload._replace(**{field: b"changed"})
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "content changed"):
                mock.run(self.data, self.state, altered)

    def test_only_fixed_mock(self):
        for section, key, value in (("common", "run_ref", "SIM-02"),
                                    ("T17.0", "build_only", False),
                                    ("T17.0", "restore_target_ref", "SIM-Mail")):
            changed = dict(self.data, **{section: dict(self.data[section], **{key: value})})
            with self.assertRaises(ValueError):
                mock.run(changed, self.state, self.payload)
        self.state["messages"]["SIM-Copy-A-01"]["owner"] = "SIM-B"
        with self.assertRaises(ValueError):
            mock.run(self.data, self.state, self.payload)

    def test_artifact_drift(self):
        for role in ("candidate", "gated"):
            mock._write(self.root / (role + ".txt"), b"SIM-gated", 0o400)
        with self.assertRaisesRegex(ValueError, "artifact drift"):
            mock._artifacts(self.root, self.row)

    def test_source_changed_while_frozen(self):
        source = self.root / "source"
        mock._seed(source, self.state, self.payload)
        manifest = mock._manifest(source)
        (source / "SIM-Mail/SIM-Copy-B-01").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "during freeze"):
            mock._backup(source, self.root / "vault", manifest)
        self.assertFalse((self.root / "vault").exists())

    def test_reject_existing_target_and_damaged_archive(self):
        source, vault = self.root / "source", self.root / "vault"
        mock._seed(source, self.state, self.payload)
        manifest = mock._manifest(source)
        digest = mock._backup(source, vault, manifest)
        with self.assertRaisesRegex(ValueError, "new location"):
            mock._restore(vault, digest, manifest, source)
        edited = dict(manifest)
        edited.pop("SIM-Control/state.json")
        with self.assertRaisesRegex(ValueError, "manifest"):
            mock._restore(vault, digest, edited, self.root / "target")
        vault.chmod(0o600)
        vault.write_bytes(b"changed")
        vault.chmod(0o400)
        with self.assertRaisesRegex(ValueError, "Backup changed"):
            mock._restore(vault, digest, manifest, self.root / "target")
        self.assertFalse((self.root / "target").exists())

    def test_damaged_restore(self):
        for case in ("permission", "missing", "content", "calendar", "extra"):
            with self.subTest(case=case):
                root = self.root / case
                mock._seed(root, self.state, self.payload)
                manifest = mock._manifest(root)
                control = root / "SIM-Control/state.json"
                if case == "permission":
                    control.chmod(0o640)
                elif case == "missing":
                    control.unlink()
                elif case == "content":
                    (root / "SIM-Mail/SIM-Past-A").write_bytes(b"changed")
                elif case == "calendar":
                    (root / mock.CALENDAR).write_bytes(ICS.replace(b"\r\n", b"\n"))
                else:
                    mock._write(root / "SIM-Mail/extra", b"duplicate")
                with self.assertRaises(ValueError):
                    mock._reopen(root, manifest)

    def test_time_limits(self):
        mock._timing(self.row, accepted=1020, resumed=1800)  # Inclusive limits.
        for change in ({"checkpoint": 119}, {"accepted": 1021, "resumed": 1100}, {"resumed": 1801}):
            with self.assertRaises(ValueError):
                mock._timing(self.row, **change)
