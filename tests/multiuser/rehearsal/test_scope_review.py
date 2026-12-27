"""T02.3 scope tests. All role inputs come from the offline SIM-01 fixture."""
from copy import deepcopy
import json
import unittest

import context19
import authority
import delivery
import identity
import participants
import policy_matrix
import recovery
import scope_review
import signoff


class ScopeReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = context19.load()
        reference = signoff.run()
        tasks = {"T02.1": identity.offline(data), "T02.2": policy_matrix.offline(data),
                 "T16.1": delivery.offline(data), "T17.1": recovery.offline(data)}
        cls.inputs = dict(data=data, reference=reference, participants=participants.review(data, reference, tasks),
                          authorities=authority.review(data, reference, tasks))

    def reject(self, path, value):
        test = deepcopy(self.inputs)
        row = test
        for key in path[:-1]:
            row = row[key]
        row[path[-1]] = value
        with self.subTest(path=path), self.assertRaisesRegex(ValueError, "^Invalid SIM-01 scope review$"):
            scope_review.review(**test)

    def test_scope_excludes_real_approvals_and_comparison(self):
        result = scope_review.review(**self.inputs)
        self.assertEqual(result["namespace"], "SIM-Team")
        self.assertEqual(result["domain_ref"], "SIM-Domain")
        self.assertEqual(result["subjects"], ["SIM-A", "SIM-B"])
        self.assertEqual(result["reviewer_ref"], "SIM-QA")
        self.assertEqual(result["simulated_policies"], ["explicit-history"])
        self.assertEqual(result["excluded_policies"], ["verified-email"])
        self.assertEqual(result["approved_policies"], [])
        self.assertEqual(result["human_signatures"], [])
        for key in ("domain_wide", "target_tested", "pilot_approved", "release_approved"):
            self.assertIs(result[key], False)
        self.assertEqual(result["public_gate"], "keep_closed")
        self.assertEqual(result["validity"], dict(mode="current_mock_run_only", run_ref="SIM-01",
                                                  config_ref="SIM-Config1", target_expires_at=None))
        self.assertEqual(result["assertion_ttl_seconds"], 86400)
        self.assertEqual(result["routes"], {
            "SIM-Route-A": dict(owner="SIM-B", state="bound", revision=4),
            "SIM-Route-B": dict(owner="SIM-B", state="blocked", revision=3),
            "SIM-Route-A2": dict(owner="SIM-A", state="bound", revision=2),
        })
        for token in ("@", "orchard.test", "local-", "audit_id", "X-Auth-"):
            self.assertNotIn(token, json.dumps(result))

    def test_review_cannot_be_its_own_evidence(self):
        for role in ("SIM-A", "SIM-B", "SIM-Identity", "SIM-Platform"):
            self.reject(("reference", "scope", "reviewer_ref"), role)
        for role in ("proxy", "identity"):
            self.reject(("authorities", role, "owner_ref"), "SIM-QA")
        self.reject(("participants", "SIM-B", "subject"), "SIM-QA")
        self.reject(("authorities", "identity", "record_ref"), "SIM-Proxy-Review")

    def test_cannot_relabel_source_or_substitute_role_records(self):
        for field, value in (("config_ref", "SIM-Other"), ("namespace", "SIM-Other"), ("matches", 1),
                             ("human_confirmed", True), ("domain_ref", "SIM-Other"), ("evidence_mode", "loopback")):
            self.reject(("authorities", "proxy", field), value)
        self.reject(("authorities", "identity", "assertion_ttl_seconds"), 86401)
        self.reject(("authorities", "identity", "assertion_age_measured"), True)
        self.reject(("authorities", "identity", "channels", "SIM-A"), "SIM-BoxB")
        self.reject(("authorities", "proxy", "upstream_tested"), True)
        self.reject(("participants", "SIM-A", "source"), "loopback")
        self.reject(("participants", "SIM-B", "human_confirmed"), 0)
        self.reject(("participants", "SIM-B", "current_route"), "SIM-Route-B")
        self.reject(("participants", "SIM-B", "observed", "hidden_before"), [])
        self.reject(("participants", "SIM-A"), self.inputs["participants"]["SIM-B"])

    def test_reject_scope_and_validity_drift(self):
        for key, value in (("domain_wide", True), ("retest_rules", []), ("subjects", ["SIM-A"]),
                           ("approved_policies", ["explicit-history"]), ("simulated_policies", ["verified-email"])):
            self.reject(("reference", "scope", key), value)
        self.reject(("data", "common", "run_ref"), "SIM-02")
        self.reject(("data", "common", "config_ref"), "SIM-Config2")
        self.reject(("reference", "decision", "human_signatures"), ["SIM-QA"])

    def test_combine_all_matching_rules_in_original_order(self):
        scope = scope_review.review(**self.inputs)
        base = ["T02", "dependent_T16", "dependent_T17"]
        self.assertEqual(scope_review.retest_for(["scope"]), base)
        self.assertEqual(scope_review.retest_for(["namespace"]), base + ["existing_mailbox_ownership"])
        combined = base + ["existing_mailbox_ownership", "T16", "T17_delivery_restart_reconciliation",
                           "T17.3", "affected_identity_tls_delivery", "pin_artifacts_again", "affected_T17",
                           "target_end_to_end"]
        keys = ["commit", "namespace", "volume", "namespace", "queue", "address_mapping"]
        self.assertEqual(scope_review.retest_for(keys), combined)
        self.assertEqual(scope_review.retest_for(list(reversed(keys))), combined)
        self.assertEqual(len(scope["retest_by_change"]), 24)
        for key, tasks in scope["retest_by_change"].items():
            self.assertEqual(scope_review.retest_for([key]), tasks)

    def test_out_of_scope_changes_are_not_treated_as_no_retest(self):
        for changes in ([], "namespace", ["not_known"], ["namespace", "other"], [True], [[]], None):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                scope_review.retest_for(changes)

    def test_no_shared_mutable_reference(self):
        scope = scope_review.review(**self.inputs)
        scope["retest_rules"][0]["changes"].clear()
        scope["retest_by_change"]["namespace"].clear()
        scope["routes"]["SIM-Route-A"]["owner"] = "SIM-A"
        new = scope_review.review(**self.inputs)
        self.assertEqual(new["routes"]["SIM-Route-A"]["owner"], "SIM-B")
        self.assertIn("namespace", new["retest_rules"][0]["changes"])
        self.assertIn("existing_mailbox_ownership", new["retest_by_change"]["namespace"])


if __name__ == "__main__":
    unittest.main()
