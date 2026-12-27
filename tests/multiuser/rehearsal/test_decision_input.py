"""T17.5. The T17.4 handoff cannot issue a permission or accept a new scope."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import context19
import cross_review as qa
import decision_input as handoff
import evidence
from lab import Failure
import run
from signoff import _digest


class DecisionInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.base = run.run()["offline"]
        cls.base.pop("T17.5", None)
        cls.review = cls.base["T17.4"]

    def test_projection_is_closed_and_independent(self):
        base = deepcopy(self.base)
        base["T17.5"] = {"release_approved": True, "private": "not-an-input"}
        out = handoff.verify(self.data, base)
        self.assertEqual(out["review_sha256"], self.review["review_sha256"])
        self.assertEqual(out["evidence_sha256"], _digest(self.review["sources"]))
        self.assertEqual(out["review_batch"], 27)
        self.assertEqual(out["source"], "offline")
        self.assertIsNone(out["program"])
        self.assertIsNone(out["platform"])
        self.assertEqual(out["reviewer_ref"], "SIM-QA")
        self.assertEqual(out["record_refs"], sorted(self.review["records"]))
        self.assertEqual(out["subjects"], ["SIM-A", "SIM-B"])
        self.assertEqual(out["policy"], "explicit-history")
        self.assertEqual(out["isolated_control"], "SIM-F13-Delivery")
        self.assertEqual(out["user_missing"], 1)
        self.assertEqual(out["automatic_resends"], 0)
        self.assertEqual(out["delta_outcome"], "unknown")
        self.assertEqual(out["target"], "not_signed")
        self.assertEqual(out["public_gate"], "keep_closed")
        self.assertEqual(out["human_signatures"], [])
        for key in ("candidate_approved", "pilot_approved", "release_approved", "deployment_approved",
                    "target_tested", "service_resumed", "published", "human_review", "resend_approved",
                    "import_approved"):
            self.assertIs(out[key], False)
        for text in ("@", "not-an-input", "BEGIN", str(context19.REPO)):
            self.assertNotIn(text, json.dumps(out))
        with self.assertRaises(ValueError):
            evidence.target_inventory(out)
        out["target_rechecks"]["T17.4"].clear()
        out["subjects"].clear()
        self.assertEqual(base, dict(self.base, **{"T17.5": {"release_approved": True, "private": "not-an-input"}}))

    def test_missing_or_changed_prerequisite(self):
        for key in (*qa.BASE, "T17.4"):
            altered = dict(self.base)
            del altered[key]
            with self.subTest(key=key), self.assertRaises(qa.ReturnTo) as err:
                handoff.verify(self.data, altered)
            self.assertEqual(err.exception.stage, key)

    def test_rehashed_permissions_and_relabelled_runs(self):
        for field, value in (("batch", 28), ("environment_ref", "SIM-Other"), ("source", "loopback"),
                             ("target", "signed"), ("human_signatures", ["SIM-QA"]), ("import_approved", True),
                             ("pilot_approved", True), ("deployment_approved", True), ("candidate_approved", True),
                             ("release_approved", True), ("public_gate", "open"), ("reviewer_ref", "SIM-Release"),
                             ("target_rechecks", {})):
            row = dict(self.review, **{field: value})
            row["review_sha256"] = _digest({k: v for k, v in row.items() if k != "review_sha256"})
            with self.subTest(field=field), self.assertRaises(qa.ReturnTo):
                handoff.verify(self.data, dict(self.base, **{"T17.4": row}))

    def test_correct_outer_record_still_needs_a_matching_replay(self):
        altered = dict(self.review, target="signed")
        with patch.object(qa, "review", return_value=altered) as replay, self.assertRaises(qa.ReturnTo):
            handoff.verify(self.data, self.base, identity_reference={"mock": 1}, delivery_reference={"mock": 2})
        replay.assert_called_once_with(self.data, self.base, None, identity_reference={"mock": 1},
                                       delivery_reference={"mock": 2})

    def test_f13_and_supplement_are_separate_conditions(self):
        mutations = (("control", "blocked", False), ("control", "records", {"fake": {}}),
                     ("control", "disposition", "confirmed_received"), ("control", "resend_approved", True),
                     ("recovery", "service_resumed", True), ("delivery", "user_missing", 0),
                     ("delivery", "automatic_resends", 1), ("delivery", "delta_outcome", "accepted"))
        for section, field, value in mutations:
            base = deepcopy(self.base)
            replay = deepcopy(self.review)
            if section == "control":
                base["T16.4"]["roles"]["control"][field] = value
            else:
                replay[section][field] = value
            with self.subTest(field=field), patch.object(qa, "review", return_value=replay), \
                    self.assertRaises(qa.ReturnTo):
                handoff.verify(self.data, base)

    def test_reject_extra_control_or_bad_metadata_size(self):
        lab = dict.fromkeys(("backup", "checkpoint", "controls", "inventory", "measurement",
                             "program", "recovery", "rollback", "temporary_data_removed"))
        delta = {"imported": False}
        lab["delta"] = dict(delta, preserved_bytes=100)
        with patch.object(handoff, "DELTA", _digest(delta)):
            handoff._lab(lab)
            with self.assertRaises(Failure):
                handoff._lab(dict(lab, import_approved=True))
            for change in ({"preserved_bytes": True}, {"preserved_bytes": 0}, {"preserved_bytes": 1.0},
                           {"imported": True}, {"import_approved": True}):
                with self.subTest(change=change), self.assertRaises(Failure):
                    handoff._lab(dict(lab, delta={**lab["delta"], **change}))

    def test_missing_or_malformed_lab_never_falls_back_to_model(self):
        for group in ({}, [], {"T17.3": {"lab": None}}, {"T17.3": {"lab": {"private": True}}}):
            with self.subTest(group=group), self.assertRaises(qa.ReturnTo) as err:
                handoff.verify(self.data, self.base, group)
            self.assertNotIn("private", str(err.exception))

    def test_reject_unreviewed_inventory(self):
        altered = deepcopy(self.data)
        altered["common"]["run_ref"] = "SIM-Other"
        with self.assertRaises(qa.ReturnTo):
            handoff.verify(altered, self.base)
