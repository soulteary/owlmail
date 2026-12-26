"""Offline checks for T02.1. Only the reviewed SIM-01 fixture is used."""
from copy import deepcopy
import json
import unittest

import check
import identity_mock as model


class IdentityMockTests(unittest.TestCase):
    def setUp(self):
        self.data = check.read(check.HERE / "mock.json")
        self.report = model.run(self.data)
        self.cases = self.report["cases"]

    def test_only_fixed_mock(self):
        with self.assertRaises(ValueError):
            model.run(check.read(check.HERE / "target.example.json"))
        for field, value in (("channel_b_ref", "SIM-BoxA"), ("channel_a_ref", "SIM-Owl"),
                             ("independent_control", False), ("stable_nonreused_id", False),
                             ("participant_b_ref", "SIM-A"), ("namespace_ref", "SIM-Other"),
                             ("claim_policy", "verified-email")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                data = deepcopy(self.data)
                data["T02.0"][field] = value
                model.run(data)

    def test_identity_allowlist(self):
        client = {model.USER.lower(): "SIM-B", model.EMAIL: "b@orchard.test", model.VERIFIED: True}
        upstream = {model.USER: "SIM-A", "namespace": "SIM-Other", "role": "SIM-Role"}
        self.assertEqual(model._forward(client, upstream, True), {model.USER: "SIM-A"})
        self.assertEqual(model._forward(client, upstream, False), {})
        self.assertEqual(self.cases["client_fields_removed"]["delivery_state"], "verification_required")

    def test_rejection_and_availability(self):
        for name in ("auth_failed", "untrusted_peer", "missing_subject", "subject_changed",
                     "auth_timeout", "control_unavailable"):
            with self.subTest(name=name):
                row = self.cases[name]
                self.assertEqual(row["status"], 503 if name in ("auth_timeout", "control_unavailable") else 401)
                self.assertEqual(row["visible"], [])
                if name in ("auth_failed", "auth_timeout", "untrusted_peer", "subject_changed"):
                    self.assertFalse(row["forwarded"])

    def test_missing_or_insufficient_evidence(self):
        self.assertEqual(self.cases["no_email"]["delivery_state"], "unbound")
        for name in ("missing_evidence", "non_session", "non_warden", "wrong_version",
                     "password", "sms", "totp", "directory", "amr", "wrong_channel",
                     "wrong_inbox", "wrong_subject", "challenge_mismatch", "challenge_failed",
                     "local_case", "plus_tag", "future_evidence"):
            with self.subTest(name=name):
                row = self.cases[name]
                self.assertEqual((row["status"], row["delivery_state"]), (200, "verification_required"))
                self.assertEqual((row["visible"], row["history_state"]), ([], "none"))

    def test_expiry_and_refresh_preserve_only_own_mail(self):
        self.assertEqual(self.report["assertion_ttl_seconds"], 86400)
        self.assertEqual(self.cases["before_expiry"]["delivery_state"], "bound")
        for name in ("expired", "email_changed", "email_restored"):
            self.assertEqual(self.cases[name]["delivery_state"], "verification_required")
            self.assertEqual(self.cases[name]["visible"], ["SIM-Existing-A"])
        proof = model._Proof("SIM-A", "A+tag@ORCHARD.TEST", "SIM-BoxA")
        login = model._Login("SIM-A", "A+tag@orchard.test", proof)
        for age, valid in ((-1, False), (0, True), (86399, True), (86400, False), (86401, False)):
            self.assertEqual(login.verified({"SIM-A": "SIM-BoxA"}, age), valid)
        self.assertIsNone(login.refresh("SIM-A", "").refresh("SIM-A", login.email).proof)

    def test_handoff_and_conflict_are_isolated(self):
        self.assertEqual(self.report["namespace"], "SIM-Team")
        self.assertEqual(self.report["verified_routes"], {"a@orchard.test": "SIM-A", "b@orchard.test": "SIM-B"})
        self.assertEqual((self.report["claim_policy"], self.report["retained"]), ("explicit-history", 2))
        for name in ("verified_a", "verified_b"):
            row = self.cases[name]
            self.assertEqual((row["delivery_state"], row["history_state"], row["visible"]), ("bound", "retained", []))
        self.assertEqual(self.cases["conflict"]["delivery_state"], "conflict")
        self.assertEqual(self.cases["conflict"]["visible"], [])
        self.assertEqual(self.report["case_count"], len(self.cases))
        self.assertEqual(json.loads(json.dumps(self.report)), model.run(self.data))
        self.assertEqual(self.data, check.read(check.HERE / "mock.json"))


if __name__ == "__main__":
    unittest.main()
