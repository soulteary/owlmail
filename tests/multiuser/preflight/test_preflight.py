"""Offline contract for the preparation checklist, not a deployment test."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest

import check
import demo
import orchard


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.data = check.read(check.HERE / "mock.json")

    def expect(self, code, status, **fields):
        actual, result = check.inspect(self.data)
        self.assertEqual((actual, result["status"]), (code, status))
        self.assertIs(result["release_approved"], False)
        self.assertEqual(result["public_gate"], "keep_closed")
        for field, value in fields.items():
            self.assertEqual(result[field], value)

    def test_template_has_no_defaults(self):
        self.data = check.read(check.HERE / "target.example.json")
        self.assertEqual(self.data["kind"], "target")
        for section in ("common", "T02.0", "T16.0", "T17.0"):
            self.assertTrue(all(v is None for v in self.data[section].values()))
        self.expect(1, "incomplete", blocked=[])

    def test_mock_cannot_be_relabelled_as_target(self):
        self.data["kind"] = "target"
        self.expect(2, "invalid")
        with self.assertRaises(ValueError):
            orchard.simulate(self.data)
        for row in self.data.values():
            if isinstance(row, dict):
                for key, value in row.items():
                    if key.endswith("_ref") and value:
                        row[key] = value.replace("SIM-", "TEST-")
        self.expect(2, "invalid", invalid=["T17.0.candidate_sha256", "T17.0.gated_sha256"])
        release = self.data["T17.0"]
        release.update(candidate_sha256="a" * 64, gated_sha256="b" * 64)
        self.expect(0, "needs_human_review")
        release["gated_sha256"] = release["candidate_sha256"]
        self.expect(1, "blocked", blocked=["T17.0.executables"])

    def test_history_continuity_is_conditional(self):
        row = self.data["T02.0"]
        row["claim_policy"] = "verified-email"
        self.expect(1, "incomplete", missing=["T02.0.history_continuity_ref"])
        row["history_continuity_ref"] = "SIM-Continuity"
        self.expect(0, "mock_consistent")
        row["independent_control"] = False
        self.expect(1, "blocked", blocked=["T02.0.independent_control"])

    def test_cross_checks(self):
        original = self.data
        for task, field, value, reason in (
            ("T02.0", "participant_b_ref", "SIM-A", "participants"),
            ("T02.0", "channel_a_ref", "SIM-Owl", "channels"),
            ("T16.0", "domain_ref", "SIM-Other", "domain"),
            ("T16.0", "smtp_target_ref", "SIM-BoxB", "smtp_target"),
            ("T16.0", "smtp_backend_count", 2, "smtp_backend_count"),
            ("T16.0", "result_writeback", False, "result_writeback"),
            ("T17.0", "storage_owner_ref", "SIM-QA", "storage_owner_ref.reviewer_conflict"),
            ("T17.0", "restore_target_ref", "SIM-Control", "restore_overlap"),
            ("T17.0", "restore_target_ref", "SIM-Vault", "restore_overlap"),
            ("T17.0", "control_ref", "SIM-Mail", "restore_overlap"),
            ("T17.0", "backup_medium_ref", "SIM-Control", "restore_overlap"),
            ("T17.0", "rollback_ref", "SIM-Restore", "restore_overlap"),
            ("T17.0", "freeze_end_utc", "2027-01-10T02:00:00Z", "freeze_window"),
            ("T17.0", "rto_seconds", 0, "rto_seconds"),
        ):
            with self.subTest(field=field, value=value):
                self.data = deepcopy(original)
                self.data[task][field] = value
                self.expect(1, "blocked", blocked=[task + "." + reason])

    def test_zero_rpo_is_known(self):
        self.expect(0, "mock_consistent", missing=[])
        self.data["T17.0"]["rpo_seconds"] = None
        self.expect(1, "incomplete", missing=["T17.0.rpo_seconds"])

    def test_oci_needs_platform_manifests(self):
        row = self.data["T17.0"]
        row["format"] = "oci"
        self.expect(1, "incomplete", missing=["T17.0.candidate_manifest_sha256", "T17.0.gated_manifest_sha256"])
        row.update(candidate_manifest_sha256="c" * 64, gated_manifest_sha256="d" * 64)
        self.expect(0, "mock_consistent")
        row["format"] = "binary"
        self.expect(1, "blocked", blocked=["T17.0.unexpected_oci"])

    def test_invalid_values_and_types(self):
        original = self.data
        for task, field, value in (
            ("T02.0", "claim_policy", "other"),
            ("T16.0", "smtp_backend_count", True),
            ("T16.0", "implicit_tls", 1),
            ("T17.0", "freeze_start_utc", "2027-02-29T02:00:00Z"),
            ("T17.0", "candidate_sha256", "sha256:wrong"),
            ("T17.0", "candidate_sha256", "0" * 64),
            ("T17.0", "rpo_seconds", -1),
            ("T17.0", "restore_target_ref", ["SIM-Example"]),
        ):
            with self.subTest(field=field):
                self.data = deepcopy(original)
                self.data[task][field] = value
                self.expect(2, "invalid", invalid=[task + "." + field])

    def test_bad_inputs_do_not_echo_keys_values_or_paths(self):
        marker = "private-marker"
        valid = json.dumps(self.data)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / marker
            for payload in (
                None, b"\xff", "[]", valid[:-1], valid.replace("SIM-A\"", marker + "@example.test\""),
                valid.replace('"kind":', '"kind":"mock","kind":'),
                valid.replace('"kind":', '"' + marker + '":'),
                valid.replace('"rpo_seconds": 0', '"rpo_seconds": NaN'),
                valid.replace('"schema_version": 1', '"schema_version": true'),
            ):
                if payload is not None:
                    path.write_bytes(payload if isinstance(payload, bytes) else payload.encode())
                with redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(check.main([str(path)]), 2)
                self.assertNotIn(marker, output.getvalue())
                self.assertFalse(json.loads(output.getvalue())["release_approved"])

    def test_simulation_rechecks_inventory(self):
        for name, task, key, value, _ in demo.CASES:
            with self.subTest(case=name), self.assertRaises(ValueError):
                altered = deepcopy(self.data)
                altered[task][key] = value
                orchard.simulate(altered)

    def test_changed_snapshot_is_rejected(self):
        payload, digest = orchard.snapshot({"owner": "SIM-A"})
        with self.assertRaises(ValueError):
            orchard.reopen(payload.replace(b"SIM-A", b"SIM-B"), digest)

    def test_walkthrough(self):
        result = demo.run()
        self.assertEqual(result["inventory"]["status"], "mock_consistent")
        self.assertEqual(len(result["blocked_controls"]), 9)
        sim = result["simulation"]
        self.assertEqual(sim["identity"]["first_unverified"], "verification_required")
        self.assertEqual(sim["identity"]["before_reassignment"], "conflict")
        self.assertEqual([(s["A"], s["B"], s["retained"]) for s in sim["identity"]["stages"]],
                         [(0, 0, 2), (0, 0, 2), (1, 1, 2), (1, 1, 3), (1, 1, 3), (2, 2, 3)])
        owners = sim["identity"]["owners"]
        self.assertEqual((owners["SIM-Copy-A-01"], owners["SIM-Copy-B-02"]), ("SIM-A", "SIM-B"))
        self.assertEqual(sum(v is None for v in owners.values()), 3)
        event = sim["delivery"]
        self.assertEqual(owners[event["copy_id"]], "SIM-B")
        self.assertEqual((event["state"], event["revision"], event["attempt"]), ("accepted", 2, 1))
        self.assertTrue(event["projection_pending_before"])
        self.assertFalse(event["projection_pending_after"])
        recovery = sim["recovery"]
        self.assertEqual((recovery["messages"], recovery["tracked_copies"]), (7, 1))
        self.assertTrue(recovery["restart_matches"])
        self.assertFalse(recovery["timing_measured"])


if __name__ == "__main__":
    unittest.main()
