from copy import deepcopy
import unittest
from unittest.mock import patch

import check
import dispatch
import rehearse
import release_review as review
import restore_mock
import signoff


class ReleaseReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = check.read(check.HERE / "mock.json")
        cls.root = check.HERE.parents[2]
        cls.inputs = dict(data=data, identity=signoff.run(), batch=dispatch.run(),
                          initial=rehearse.run()["tasks"], restore=restore_mock.run(data))

    def reject(self, *changes):
        for path, value in changes:
            with self.subTest(path=path):
                inputs = deepcopy(self.inputs)
                obj = inputs
                for key in path[:-1]:
                    obj = obj[key]
                obj[path[-1]] = value
                with self.assertRaises(ValueError):
                    review.assemble(root=self.root, **inputs)

    def test_never_authorizes(self):
        report = review.assemble(root=self.root, **self.inputs)
        self.assertFalse(report["published"] or report["release_approved"] or report["target_tested"])
        tasks = report["tasks"]
        self.assertEqual(tasks["T17.5"]["target"], dict.fromkeys(("T02", "T16", "T17"), "not_signed"))
        self.assertFalse(tasks["T17.5"]["pilot_approved"])
        self.assertEqual(tasks["T17.5"]["decision"], "keep_public_gate_closed")
        self.assertEqual(tasks["T17.4"]["evidence_sha256"]["T16.2–T16.3"], tasks["T16.4"]["source_sha256"])
        self.assertFalse(tasks["T17.2"]["release_candidate_frozen"])

    def test_fixture_pair(self):
        self.reject((["data", "common", "run_ref"], "SIM-02"),
                    (["initial", "T17.1", "artifacts", "gated_sha256"], "0"*64),
                    (["initial", "T17.1", "artifacts", "product_built"], True),
                    (["restore", "candidate_sha256"], "1"*64))

    def test_identity_and_delivery(self):
        self.reject((["identity", "decision", "human_signatures"], ["SIM-A"]),
                    (["identity", "public_gate"], "open"), (["identity", "release_approved"], True),
                    (["identity", "scope", "approved_policies"], ["explicit-history"]),
                    (["batch", "preflight_delivery_id"], "other"),
                    (["batch", "tasks", "T16.3", "unreconciled"], ["unknown"]))

    def test_recovery_graph(self):
        self.reject((["restore", "checkpoint", "ics_sha256"], "other"),
                    (["restore", "freeze", "writers"], 1),
                    (["restore", "recovery", "routes", "a@orchard.test", 0], "SIM-A"),
                    (["restore", "recovery", "copies", "SIM-Copy-A-01", "owner"], "SIM-B"),
                    (["restore", "recovery", "copies", "SIM-Wait", "owner"], "SIM-C"),
                    (["restore", "recovery", "copies", "SIM-Copy-B-01", "attachment_sha256"], "bad"),
                    (["restore", "blocked_controls"], []), (["restore", "restart_matches"], False))

    def test_preserved_delta(self):
        self.reject((["restore", "rollback", "automatic_resends"], 1),
                    (["restore", "rollback", "imported"], True),
                    (["restore", "rollback", "reconciled"], False),
                    (["restore", "rollback", "standalone_uses_multiuser"], True),
                    (["restore", "timing", "rpo_basis"], "base_only"),
                    (["restore", "timing", "rto_seconds"], 901),
                    (["restore", "timing_measured"], True))

    def test_contract_drift(self):
        original = check.read
        for filename, key, value in [("review.json", "pending", []), ("versions.json", "gorge", "changed"),
                                     ("multiuser.json", "x-owlmail-public-startup-gated", False)]:
            def changed(path):
                doc = original(path)
                if path.name == filename:
                    doc[key] = value
                return doc
            with self.subTest(filename=filename), patch.object(check, "read", changed), self.assertRaises(ValueError):
                review.references(self.root)
