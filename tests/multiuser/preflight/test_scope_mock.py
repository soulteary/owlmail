"""SIM-01 policy boundaries, independently of the mail history assertions."""
from copy import deepcopy
import json
import unittest

import check
import history
from history_mock import A, B, NEW, ORIGINAL, OTHER
from scope_mock import review


class ScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.read(check.HERE / "mock.json")
        cls.replay = history.run()

    def test_only_named_samples_and_no_real_approval(self):
        scope = review(self.data, self.replay)
        self.assertEqual(json.loads(json.dumps(scope)), scope)
        self.assertEqual((scope["kind"], scope["namespace"], scope["domain_ref"], scope["domain"]),
                         ("mock", "SIM-Team", "SIM-Domain", "orchard.test"))
        self.assertEqual((scope["identity_owner_ref"], scope["reviewer_ref"]), ("SIM-Identity", "SIM-QA"))
        self.assertEqual(scope["subjects"], [A, B])
        self.assertEqual(scope["addresses"], [ORIGINAL, OTHER, NEW])
        self.assertEqual(scope["blocked_addresses"], [OTHER])
        self.assertEqual(scope["simulated_policies"], ["explicit-history"])
        self.assertEqual(scope["excluded_policies"], [scope["comparison_only"]])
        self.assertFalse(scope["domain_wide"] or scope["approved_policies"] or scope["release_approved"])
        namespace_checks = {test for rule in scope["retest_rules"] if "namespace" in rule["changes"]
                            for test in rule["retest"]}
        self.assertEqual(namespace_checks, {"T02", "dependent_T16", "dependent_T17", "existing_mailbox_ownership"})

    def test_wrong_inventory_or_review_roles(self):
        for section, key, value in (("common", "run_ref", "SIM-02"), ("common", "config_ref", "SIM-Config2"),
                                    ("common", "reviewer_ref", "SIM-Identity"),
                                    ("T02.0", "namespace_ref", "SIM-Other"),
                                    ("T02.0", "history_continuity_ref", "SIM-Proof-A")):
            altered = deepcopy(self.data)
            altered[section][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                review(altered, self.replay)
        with self.assertRaises(ValueError):
            review(check.read(check.HERE / "target.example.json"), self.replay)

    def test_foreign_batch_or_expanded_approval(self):
        for key, value in (("run_ref", "SIM-02"), ("inventory_sha256", "1" * 64),
                           ("configured_policy", "verified-email"), ("comparison_only", None),
                           ("release_approved", True), ("target_tested", True),
                           ("domain_wide", True), ("approved_policies", ["verified-email"])):
            with self.subTest(field=key), self.assertRaises(ValueError):
                review(self.data, dict(self.replay, **{key: value}))

    def test_larger_scope_or_reused_proof(self):
        changes = (
            lambda x, y: x["subjects"].append("SIM-C"),
            lambda x, y: y["audit"][1].update(namespace="SIM-Other"),
            lambda x, y: x["routes"].update({"*@orchard.test": x["routes"][NEW]}),
            lambda x, y: y["routes"][OTHER].update(state="bound"),
            lambda x, y: x["messages"]["SIM-Past-A"].update(address="a@other.test"),
            lambda x, y: x["continuity"].append(y["continuity"][0]),
            lambda x, y: y["continuity"][0].update(subject=B),
            lambda x, y: y["continuity"][0].update(end=13),
            lambda x, y: y["continuity"][0].update(start=False),
            lambda x, y: y["continuity"].pop(),
            lambda x, y: y["received"].update({"SIM-Past-A2": 7}),
            lambda x, y: y["messages"]["SIM-Past-A"].update(owner=B),
            lambda x, y: x["messages"]["SIM-Past-A"].update(owner=A),
            lambda x, y: x["claims"].update({ORIGINAL: "direct"}),
        )
        for i, mutate in enumerate(changes):
            replay = deepcopy(self.replay)
            policies = replay["policies"]
            mutate(policies["explicit-history"], policies["verified-email"])
            with self.subTest(case=i), self.assertRaises(ValueError):
                review(self.data, replay)
