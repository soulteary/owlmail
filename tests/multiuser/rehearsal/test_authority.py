"""T02.3 owner evidence without private programs, traffic or a deployment."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import context19
import authority
import identity
import lab
import signoff


def downstream():
    """Only literal SIM-01 observations are permitted in the offline verifier tests."""
    users = ("SIM-A", "SIM-B")
    routes = {"SIM-Route-A": dict(state="bound", owner=users[0], revision=2),
              "SIM-Route-B": dict(state="bound", owner=users[1], revision=2)}
    bound = dict(delivery_state="bound", history_state="retained")
    conflict = dict(delivery_state="conflict", history_state="none")
    required = dict(delivery_state="verification_required", history_state="none")
    refreshed = {k: dict(required, visible=["SIM-Copy-B-01"]) for k in ("expired", "email_changed", "email_restored")}
    refreshed["current"] = dict(bound, visible=["SIM-Copy-B-01"])
    initial = dict(
        kind="mock", task="T02.1", target_tested=False, retained=2, missing_identity_status=401,
        missing_evidence=dict(required, visible=[]), no_email=dict(delivery_state="unbound", history_state="none",
                                                                  visible=[]),
        before_binding={k: dict(state="pending", owner=None, revision=1) for k in routes},
        first_login={k: dict(bound, visible=[]) for k in users}, conflict=dict(conflict, visible=[]), routes=routes,
        after_delivery=dict(same_copy=True, routes=deepcopy(routes), assertions=refreshed, cross_read_status=404))
    change = dict(
        claim_policy="explicit-history", verified_new_addresses_match=True,
        rotation=dict(before_verification={k: required for k in users},
                      verified_before_edit={"SIM-A": bound, "SIM-B": conflict}, independent_mock_proofs=True),
        old_claims_blocked={k: conflict for k in users}, old_claims_reassigned={k: conflict for k in users},
        current={"SIM-A": bound, "SIM-B": dict(delivery_state="bound", history_state="none")})
    return {"T02.1": initial, "T02.2": change, "gated_refused": True, "verified_email_refused": True,
            "settings_check": authority._profile_record()}


class OwnerChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.reference = signoff.run()
        cls.offline = {"T02.1": identity.offline(cls.data)}

    def test_two_distinct_unconfirmed_owners(self):
        for live, tasks in ((False, self.offline), (True, downstream())):
            with self.subTest(live=live):
                report = authority.review(self.data, self.reference, tasks, live=live)
                self.assertEqual(set(report), {"identity", "proxy"})
                user, proxy = report["identity"], report["proxy"]
                self.assertEqual((user["owner_ref"], proxy["owner_ref"]), ("SIM-Identity", "SIM-Platform"))
                self.assertNotEqual(user["record_ref"], proxy["record_ref"])
                self.assertEqual(user["source_sha256"], signoff.BASELINE["T02.1"])
                self.assertEqual(proxy["source_sha256"], signoff._digest(self.reference["proxy"]))
                self.assertEqual((user["case_count"], user["assertion_ttl_seconds"]), (32, 86400))
                self.assertFalse(user["directory_tested"] or user["assertion_age_measured"] or proxy["upstream_tested"])
                self.assertIs(user["simulated_assertions_checked"], live)
                self.assertEqual(proxy["downstream"], tasks.get("settings_check"))
                for record in report.values():
                    self.assertFalse(record["target_tested"] or record["human_confirmed"])
                    self.assertEqual(record["evidence_mode"], "loopback" if live else "offline")
                    self.assertNotIn("@", json.dumps(record))

    def test_identity_configuration_and_mapping(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "lab"
            with patch("lab.subprocess.run", return_value=Mock(stdout="gorge:unused")):
                lab.prepare(root, **{"claim-policy": "explicit-history"})
            path = root / "config/settings.json"
            original = json.loads(path.read_bytes())
            profile = authority.settings(root)
            self.assertEqual(profile["domain"], "example.test")
            self.assertEqual(profile["namespace"], "main")
            path.write_text(json.dumps(dict(original, **{"smtps-port": 1465, "pending-cleanup-interval": "1h"})))
            self.assertEqual(profile, authority.settings(root))
            for field, replacement in (
                ("identity-trusted-proxies", "other"), ("identity-namespace", "secondary"),
                ("recipient-allowed-domains", "elsewhere.test"), ("web-ip", "other"),
                ("identity-email-header", "Unknown"), ("identity-subject-header", None),
                ("identity-verified-header", "Unknown"), ("identity-extra", True),
                ("tls", 1), ("claim-policy", "verified-email"),
            ):
                path.write_text(json.dumps({**original, field: replacement}))
                with self.subTest(field=field), self.assertRaises(lab.Failure):
                    authority.settings(root)

    def test_inventory_lifecycle_and_channels(self):
        for key, value in (("stable_nonreused_id", False), ("channel_a_ref", "SIM-BoxB"),
                           ("identity_owner_ref", "SIM-QA"), ("proxy_owner_ref", "SIM-Identity")):
            modified = deepcopy(self.data)
            modified["T02.0"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                authority.review(modified, self.reference, self.offline)

    def test_reference_handoff_rejects_claim_and_proxy_drift(self):
        for path, replacement in (
            (("proxy", "config", "on_timeout"), "allow"),
            (("proxy", "config", "backend_public"), True),
            (("proxy", "checks", "failure_stopped"), 1),
            (("identity_source", "directory_ref"), "SIM-Other"),
            (("scope", "domain_wide"), True), (("scope", "namespace"), "SIM-Other"),
            (("identity", "cases", "before_expiry", "status"), 401),
            (("identity", "cases", "auth_timeout", "forwarded"), True),
            (("config_ref",), "SIM-Other"),
        ):
            ref = deepcopy(self.reference)
            node = ref
            for name in path[:-1]:
                node = node[name]
            node[path[-1]] = replacement
            with self.subTest(path=path), self.assertRaises(ValueError):
                authority.review(self.data, ref, self.offline)

    def test_all_32_results_are_bound_to_baseline(self):
        for name in self.offline["T02.1"]["cases"]:
            changed = deepcopy(self.offline)
            item = changed["T02.1"]["cases"][name]
            item["forwarded"] = not item["forwarded"]
            with self.subTest(case=name), self.assertRaises(ValueError):
                authority.review(self.data, self.reference, changed)

    def test_local_observations_cannot_be_promoted_or_mixed(self):
        for live, tasks in ((True, self.offline), (False, downstream()), (1, downstream())):
            with self.assertRaises(ValueError):
                authority.review(self.data, self.reference, tasks, live=live)
        for path, replacement in (
            (("T02.1", "missing_identity_status"), 200),
            (("T02.1", "after_delivery", "routes", "SIM-Route-B", "revision"), 3),
            (("T02.1", "after_delivery", "assertions", "expired", "delivery_state"), "bound"),
            (("T02.1", "after_delivery", "assertions", "email_changed", "visible"), []),
            (("T02.1", "target_tested"), True), (("T02.1", "retained"), 2.0),
            (("T02.2", "current", "SIM-B", "history_state"), "retained"),
            (("T02.2", "rotation", "independent_mock_proofs"), False),
            (("settings_check", "header_mapping_matches"), False),
            (("verified_email_refused",), False),
        ):
            tasks = downstream()
            node = tasks
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = replacement
            with self.subTest(path=path), self.assertRaises(ValueError):
                authority.review(self.data, self.reference, tasks, live=True)


if __name__ == "__main__":
    unittest.main()
