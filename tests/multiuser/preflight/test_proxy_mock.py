"""Synthetic T02.3 proxy review. No running services."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import check
import identity_mock
import proxy_mock


class ProxyReviewTests(unittest.TestCase):
    def setUp(self):
        self.data = check.read(check.HERE / "mock.json")
        self.identity = identity_mock.run(self.data)

    def test_review_only_selected_cases(self):
        result = proxy_mock.review(self.data, self.identity)
        self.assertEqual(result, json.loads(json.dumps(result)))
        self.assertEqual((result["kind"], result["target_tested"]), ("mock", False))
        self.assertEqual((result["owner_ref"], result["proxy_ref"]), ("SIM-Platform", "SIM-ForwardAuth"))
        self.assertEqual(len(result["cases"]), 7)
        self.assertFalse(result["cases"]["auth_timeout"]["forwarded"])
        self.assertTrue(all(result["checks"].values()))
        result["config"]["trusted_peers"].clear()
        self.assertEqual(proxy_mock.review(self.data, self.identity)["config"]["trusted_peers"], ["SIM-ForwardAuth"])

    def test_only_original_inventory_and_identity(self):
        with self.assertRaises(ValueError):
            proxy_mock.review(check.read(check.HERE / "target.example.json"), self.identity)
        for field, value in (("namespace", "SIM-Other"), ("kind", "target"), ("cases", {})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                proxy_mock.review(self.data, {**self.identity, field: value})

    def test_inconsistent_profile(self):
        for key, value in (("peer_source", "forwarded"), ("peer_network", "public"),
                           ("trusted_peers", ["SIM-Other"]), ("backend_public", True),
                           ("backend_ingress", ["SIM-ForwardAuth", "SIM-Other"]),
                           ("strip_client", []), ("copy_on_success", [*proxy_mock.HEADERS, "role"]),
                           ("on_failure", "allow"), ("on_timeout", "allow")):
            with self.subTest(key=key), patch.dict(proxy_mock.CONFIG, {key: value}), self.assertRaises(ValueError):
                proxy_mock.review(self.data, self.identity)

    def test_inconsistent_results(self):
        for name, field, bad in (("untrusted_peer", "status", 200), ("auth_failed", "forwarded", True),
                                 ("auth_timeout", "forwarded", True), ("subject_changed", "forwarded", True),
                                 ("client_fields_removed", "delivery_state", "bound"),
                                 ("verified_a", "visible", ["SIM-Past-A"]), ("verified_b", "forwarded", False)):
            changed = deepcopy(self.identity)
            changed["cases"][name][field] = bad
            with self.subTest(name=name), self.assertRaises(ValueError):
                proxy_mock.review(self.data, changed)

    def test_incorrect_forwarder_fails_despite_matching_case_summary(self):
        with patch.object(identity_mock, "_forward", return_value={}), self.assertRaises(ValueError):
            proxy_mock.review(self.data, self.identity)


if __name__ == "__main__":
    unittest.main()
