"""T17.4 identity checks use synthetic, socket-free evidence."""
from copy import deepcopy
import json
import unittest

import context19
import qa_identity
import run
from signoff import _digest, run as signoff_reference


class IdentityEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.reference = signoff_reference()
        cls.offline = run.run()["offline"]

    def reject(self, path, value, *, refresh=False):
        changed = deepcopy(self.offline)
        obj = changed
        for key in path[:-1]:
            obj = obj[key]
        obj[path[-1]] = value
        if refresh:
            review = changed["T02.3"]
            review["sources"]["scope_sha256"] = _digest(review["scope"])
            review["review_sha256"] = _digest({k: v for k, v in review.items() if k != "review_sha256"})
            changed["T16.4"]["sources"]["stages"]["T02.3"] = _digest(review)
            changed["T16.2"]["calendar"]["review_sha256"] = review["review_sha256"]
            for key in ("T17.2", "T17.3"):
                changed[key]["sources"]["T02.3"] = _digest(review)
        with self.subTest(path=path), self.assertRaisesRegex(ValueError, "^Inconsistent SIM-01 identity chain$"):
            qa_identity.verify(self.data, changed, reference=self.reference)

    def test_two_people_and_an_independent_reviewer(self):
        result = qa_identity.verify(self.data, self.offline)
        self.assertEqual(len(set(result["roles"])), 5)
        self.assertEqual(result["reviewer_ref"], "SIM-QA")
        self.assertEqual(result["visible"], {"SIM-A": 2, "SIM-B": 2})
        self.assertEqual((result["isolated"], result["notification_receipts"]), (3, 8))
        self.assertEqual(result["owners"]["SIM-Copy-A-01"], "SIM-A")
        self.assertEqual(result["routes"]["SIM-Route-A"]["owner"], "SIM-B")
        self.assertEqual(result["owners"]["SIM-Past-A"], "isolated")
        self.assertFalse(result["human_signatures"])
        self.assertEqual(result["public_gate"], "keep_closed")
        self.assertNotIn("@", json.dumps(result))
        result["routes"].clear()
        self.assertEqual(len(qa_identity.verify(self.data, self.offline)["routes"]), 3)

    def test_supplied_reference_still_checked(self):
        self.assertEqual(qa_identity.verify(self.data, self.offline),
                         qa_identity.verify(self.data, self.offline, reference=self.reference))
        with self.assertRaises(ValueError):
            qa_identity.verify(self.data, self.offline, reference=dict(self.reference, private=True))

    def test_rehashed_scope_changes(self):
        for key, value in (("domain_wide", True), ("approved_policies", ["explicit-history"]),
                           ("reviewer_ref", "SIM-Platform"), ("domain_ref", "private"),
                           ("namespace", "SIM-Other"), ("target_tested", 0)):
            self.reject(("T02.3", "scope", key), value, refresh=True)

    def test_rehashed_consent_and_directory_changes(self):
        for path, value in (
                (("participants", "SIM-B", "channel_ref"), "SIM-BoxA"),
                (("participants", "SIM-A", "human_confirmed"), True),
                (("authorities", "identity", "directory_ref"), "private"),
                (("authorities", "proxy", "upstream_tested"), True),
                (("decision", "human_signatures"), ["private"])):
            self.reject(("T02.3", *path), value, refresh=True)

    def test_old_address_must_not_move_earlier_mail(self):
        self.reject(("T02.2", "policies", "explicit-history", "copies", "SIM-Copy-A-01", "reopened"), "SIM-B")
        self.reject(("T16.1", "trace", "receiver", "owner_ref"), "SIM-A")

    def test_recovered_model_ownership(self):
        path = ("T17.3", "model", "recovery")
        self.reject((*path, "copies", "SIM-Past-A", "owner"), "SIM-B")
        self.reject((*path, "copies", "SIM-Copy-A-01", "route"), "SIM-Route-A2")
        self.reject((*path, "routes", "SIM-Route-A"), ["SIM-B", 3])
        self.reject((*path, "visible", "SIM-B"), ["SIM-Copy-A-01"])

    def test_calendar_and_control(self):
        self.reject(("T16.2", "calendar", "receipts", 0, "subject"), "SIM-B")
        self.reject(("T16.2", "calendar", "receipts", 0, "route"), "SIM-Route-B")
        self.reject(("T16.2", "calendar", "control", "copies", 0, "deleted"), False)
        self.reject(("T16.2", "final", "SIM-Copy-E-pre-AB-B", "owner"), "SIM-B")
        self.reject(("T16.2", "calendar", "review_sha256"), "0" * 64)

    def test_separation_and_handoff(self):
        self.reject(("T16.4", "roles", "records", "independent", "owner_ref"), "SIM-Operations")
        self.reject(("T16.4", "sources", "stages", "T02.3"), "0" * 64)
        self.reject(("T17.2", "sources", "T02.3"), "0" * 64)
        self.reject(("T17.3", "sources", "T02.3"), "0" * 64)
        with self.assertRaises(ValueError):
            qa_identity.verify(self.data, self.offline, self.offline)
