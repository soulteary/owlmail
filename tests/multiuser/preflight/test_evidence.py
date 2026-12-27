"""Synthetic schema tests only. A complete example is never written to the repository."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

import check
import evidence


class EvidenceIndex(unittest.TestCase):
    def setUp(self):
        self.inv = check.read(check.HERE / "target.example.json")
        self.idx = check.read(check.HERE / "evidence.example.json")

    def fill(self, oci=False):
        # Construct invented rows from the blank template. Never use SIM-01 as
        # the positive target, even after replacing the identifiers.
        for row in self.inv.values():
            if not isinstance(row, dict):
                continue
            for key in row:
                if key.endswith("_ref"):
                    row[key] = "Example-" + key
                if key in check.FLAGS:
                    row[key] = True
        self.inv["T02.0"].update(claim_policy="explicit-history", history_continuity_ref=None)
        self.inv["T16.0"].update(delivery_mode="native", smtp_target_ref=self.inv["common"]["inbox_ref"],
                               smtp_backend_count=1, outbox_db_ref="Example-DB", phorge_db_ref="Example-DB",
                               mailer_db_ref="Example-DB")
        build = self.inv["T17.0"]
        build.update(platform="linux/amd64", format="oci" if oci else "binary",
                     gated_sha256="a"*64, candidate_sha256="b"*64,
                     candidate_manifest_sha256="c"*64 if oci else None,
                     gated_manifest_sha256="d"*64 if oci else None,
                     runtime_uid=1000, runtime_gid=1000, storage_type="ext4",
                     freeze_start_utc="2027-02-01T00:00:00Z", freeze_end_utc="2027-02-01T01:00:00Z",
                     rpo_seconds=0, rto_seconds=900)
        for key in self.idx["artifacts"]:
            self.idx["artifacts"][key] = build[key]
        for group, owner in evidence.OWNERS.items():
            record = self.idx[group]
            record.update({k: self.inv["common"][k] for k in evidence.COMMON})
            record.update(inventory_sha256=evidence.inventory_digest(self.inv),
                          owner_ref=self.inv[group + ".0"][owner],
                          evidence_ref=group+"-Record", signoff_ref=group+"-Signature")

    def expect(self, code, status, field=None, label=None):
        actual, result = evidence.inspect(self.inv, self.idx)
        self.assertEqual((actual, result["status"]), (code, status), result)
        self.assertIs(result["release_approved"], False)
        self.assertIs(result["pilot_approved"], False)
        self.assertIs(result["human_review_performed"], False)
        self.assertEqual(result["public_gate"], "keep_closed")
        if field:
            self.assertIn(label, result[field])

    def test_blank_templates(self):
        for section in ("artifacts", *evidence.OWNERS):
            self.assertTrue(all(v is None for v in self.idx[section].values()))
        self.expect(1, "incomplete", "missing", "index.T17.signoff_ref")

    def test_consistent_inputs_only_permit_manual_review(self):
        for oci in (False, True):
            with self.subTest(oci=oci):
                self.fill(oci)
                self.inv = dict(reversed(list(self.inv.items())))
                self.expect(0, "needs_human_review")

    def test_inventory_digest_cli_requires_complete_target(self):
        self.fill()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "inventory"
            path.write_text(json.dumps(self.inv, indent=4))
            for name, code in ((path, 0), (check.HERE / "target.example.json", 1), (check.HERE / "mock.json", 2)):
                with self.subTest(name=name), redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(evidence.main(["--inventory-sha256", name]), code)
                report = json.loads(output.getvalue())
                self.assertEqual(report.get("inventory_sha256"), None if code else self.idx["T02"]["inventory_sha256"])
                self.assertFalse(report["release_approved"])

    def test_every_record_must_match_the_same_scope(self):
        self.fill(oci=True)
        for group in evidence.OWNERS:
            for key in self.idx[group]:
                with self.subTest(group=group, key=key):
                    original = self.idx[group][key]
                    self.idx[group][key] = None
                    self.expect(1, "incomplete", "missing", f"index.{group}.{key}")
                    if key not in ("signoff_ref", "evidence_ref"):
                        self.idx[group][key] = "1"*64 if key.endswith("_sha256") else "Other"
                        self.expect(1, "blocked", "blocked", f"index.{group}.{key}.mismatch")
                    self.idx[group][key] = original

    def test_binary_and_manifest_drift(self):
        self.fill(oci=True)
        for key in self.idx["artifacts"]:
            with self.subTest(key=key):
                original = self.idx["artifacts"][key]
                self.idx["artifacts"][key] = None
                self.expect(1, "incomplete", "missing", "index.artifacts." + key)
                self.idx["artifacts"][key] = dict(platform="linux/arm64", format="binary",
                                                  manifest_ref="Other").get(key, "1"*64)
                self.expect(1, "blocked", "blocked", "index.artifacts." + key + ".mismatch")
                self.idx["artifacts"][key] = original
        self.fill()
        self.idx["artifacts"]["gated_manifest_sha256"] = "1"*64
        self.expect(1, "blocked", "blocked", "index.artifacts.gated_manifest_sha256.mismatch")

    def test_inventory_drift_despite_unchanged_reference(self):
        self.fill()
        self.inv["T17.0"]["rto_seconds"] += 1
        for key in evidence.OWNERS:
            self.expect(1, "blocked", "blocked", f"index.{key}.inventory_sha256.mismatch")

    def test_reused_documents_and_invalid_inventory(self):
        self.fill()
        self.idx["T17"]["signoff_ref"] = self.idx["T02"]["signoff_ref"]
        self.expect(1, "blocked", "blocked", "index.T17.signoff_ref.reused")
        self.fill()
        self.inv["T16.0"]["delivery_mode"] = "legacy"
        self.expect(1, "blocked", "blocked", "T16.0.native_gap")
        self.fill()
        self.inv["common"]["reviewer_ref"] = self.inv["T02.0"]["identity_owner_ref"]
        self.expect(1, "blocked", "blocked", "T02.0.identity_owner_ref.reviewer_conflict")
        self.inv["common"]["reviewer_ref"] = self.inv["T02.0"]["participant_b_ref"]
        self.expect(1, "blocked", "blocked", "T02.0.participant_reviewer_conflict")

    def test_reject_mock_identifiers_and_fixtures(self):
        self.fill()
        mock = check.read(check.HERE / "mock.json")
        with self.assertRaises(ValueError):
            evidence.inspect(mock, self.idx)
        self.idx["T02"]["signoff_ref"] = "SIM-Signature"
        self.idx["artifacts"]["candidate_sha256"] = mock["T17.0"]["candidate_sha256"]
        self.expect(2, "invalid", "invalid", "index.T02.signoff_ref")
        self.expect(2, "invalid", "invalid", "index.artifacts.candidate_sha256")
        mock["kind"] = "target"
        self.inv = mock
        self.expect(2, "invalid", "invalid", "T17.0.gated_sha256")

    def test_invalid_documents_cannot_grant_approval_or_leak_inputs(self):
        self.fill()
        marker = "Private-Marker"
        inventory = json.dumps(self.inv)
        index = json.dumps(self.idx)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / marker
            other = Path(tmp) / "review"
            path.write_text(inventory)
            other.write_text(index)
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(evidence.main([path, other]), 0)
            self.assertNotIn("Example-", output.getvalue())
            self.assertEqual(json.loads(output.getvalue())["status"], "needs_human_review")
            for first, second in (
                (inventory, index.replace('"kind":', '"kind":"mock","kind":')),
                (inventory, index.replace('"target_evidence"', '"mock"')),
                (inventory, index.replace('"schema_version": 1', '"schema_version": true')),
                (inventory, index.replace('"T17":', '"T17":null, "' + marker + '":')),
                (inventory, index.replace('"T16":', '"release_approved":true,"T16":')),
                (inventory, index.replace('"T02-Signature"', '"'+marker+'@example.test"')),
                (inventory, "[]"), ("null", index), ("{}", index), ("{", index), (inventory, None),
            ):
                path.write_text(first)
                if second is not None:
                    other.write_text(second)
                with redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(evidence.main([path, other] if second else [path]), 2)
                self.assertNotIn(marker, output.getvalue())
                self.assertFalse(json.loads(output.getvalue())["release_approved"])
