"""Offline checks for the fault evidence join. No service, transport or account."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

import context19
import delivery_mock
import fault_review
import faults_mock
import signoff


def observations(raw):
    evidence = {}
    for row in [*raw["cases"].values(), raw["unresolved_control"]]:
        key = row["case_id"]
        body = (key + "-Event").encode()
        calendar = delivery_mock.ICS.replace(b"SIM-Event-01", body)
        evidence[key] = dict(delivery_id=key + "-Delivery", attempts=row["attempts"], copies=row["copies"],
                             receiver_evidence=row["receiver_evidence"], copy_ids=list(row["copy_ids"]),
                             body_sha256=sha256(body).hexdigest() if row["copies"] else None,
                             ics_sha256=sha256(calendar).hexdigest() if row["copies"] else None)
    return evidence


class FaultReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.raw = faults_mock.run(cls.data)
        cls.evidence = observations(cls.raw)

    def reject(self, evidence=None, raw=None, data=None):
        with self.assertRaisesRegex(ValueError, "^Invalid SIM-01 fault review$"):
            fault_review.review(self.data if data is None else data, self.raw if raw is None else raw,
                                self.evidence if evidence is None else evidence)

    def test_main_and_hold_never_share_totals(self):
        result = fault_review.review(self.data, self.raw, self.evidence)
        main = result["main"]
        self.assertEqual((main["cases"], main["attempts"], main["copies"]), (12, 14, 7))
        self.assertEqual(main["outcomes"], dict(accepted=5, failed=3, unknown=3, cancelled=1))
        self.assertEqual(main["differences"], dict(unexplained_losses=0, duplicate_copies=0, external_deliveries=0,
                                                  unexpected_resends=0, unreconciled=0))
        self.assertEqual(main["alerts"]["SIM-F02"], ["tls", "tls"])
        self.assertEqual(main["alerts"]["SIM-F10"], ["php_unavailable"])
        self.assertNotIn("SIM-F13", main["alerts"])
        self.assertEqual(result["evidence_sha256"], signoff._digest(self.evidence))
        self.assertEqual(result["model_sha256"], signoff._digest(self.raw))
        self.assertEqual(result["public_gate"], "keep_closed")
        self.assertEqual(result["human_signatures"], [])
        for key in ("target_tested", "pilot_approved", "release_approved"):
            self.assertIs(result[key], False)
        for text in ("@", "BEGIN:VCALENDAR", "orchard.test", str(context19.REPO)):
            self.assertNotIn(text, json.dumps(result))

    def test_stored_rejected_and_absent_evidence_keep_unknown(self):
        snapshot = deepcopy((self.raw, self.evidence))
        result = fault_review.review(self.data, self.raw, self.evidence)
        decisions = result["main"]["dispositions"]
        self.assertEqual(set(decisions), {"SIM-F06", "SIM-F07", "SIM-F08"})
        for key in ("SIM-F06", "SIM-F07"):
            self.assertEqual(decisions[key]["action"], "no_resend")
            self.assertEqual(decisions[key]["disposition"], "confirmed_received")
        self.assertEqual(decisions["SIM-F08"]["action"], "separate_approval_new_linked_id")
        self.assertEqual(decisions["SIM-F08"]["disposition"], "confirmed_not_received")
        hold = result["control"]
        self.assertEqual((hold["case_id"], hold["state"], hold["attempts"], hold["copies"]),
                         ("SIM-F13", "unknown", 1, 0))
        self.assertTrue(hold["isolated"] and hold["blocked"])
        self.assertIsNone(hold["receiver_evidence"])
        self.assertEqual(hold["manual_review"]["action"], "isolate_and_block")
        for record in [*decisions.values(), hold["manual_review"]]:
            self.assertIs(record["resend_approved"], False)
            self.assertIs(record["human_confirmed"], False)
            self.assertNotEqual(record["operations_ref"], record["business_ref"])
        self.assertEqual((self.raw, self.evidence), snapshot)

    def test_zero_copies_never_prove_rejection(self):
        for key, signal in (("SIM-F08", None), ("SIM-F13", "rejected"), ("SIM-F06", None)):
            with self.subTest(key=key):
                altered = deepcopy(self.evidence)
                altered[key].update(receiver_evidence=signal, copies=0, copy_ids=[], body_sha256=None, ics_sha256=None)
                self.reject(altered)

    def test_missing_extra_and_substituted_evidence(self):
        for key in self.evidence:
            with self.subTest(key=key):
                altered = dict(self.evidence)
                del altered[key]
                self.reject(altered)
        self.reject(dict(self.evidence, extra={}))
        altered = dict(self.evidence)
        altered["SIM-F08"], altered["SIM-F13"] = altered["SIM-F13"], altered["SIM-F08"]
        self.reject(altered)

    def test_duplicate_or_unrelated_copy_or_wrong_bytes(self):
        for change in (dict(copies=2, copy_ids=["SIM-F06-Copy"] * 2), dict(attempts=2),
                       dict(copy_ids=["SIM-F07-Copy"]), dict(delivery_id="SIM-F07-Delivery"),
                       dict(body_sha256=self.evidence["SIM-F07"]["body_sha256"]),
                       dict(ics_sha256=self.evidence["SIM-F07"]["ics_sha256"])):
            altered = deepcopy(self.evidence)
            altered["SIM-F06"].update(change)
            self.reject(altered)

    def test_reject_ambiguous_or_unexpected_fields(self):
        for change in (dict(copies=True), dict(attempts=1.0), dict(copy_ids=("SIM-F06-Copy",)), dict(extra="private")):
            altered = deepcopy(self.evidence)
            altered["SIM-F06"].update(change)
            self.reject(altered)
        altered = deepcopy(self.evidence)
        altered["SIM-F13"]["ics_sha256"] = self.evidence["SIM-F06"]["ics_sha256"]
        self.reject(altered)

    def test_reject_modified_ledger_even_with_matching_evidence(self):
        for change in (dict(state="accepted"), dict(alerts=[]), dict(attempts=2), dict(blocked=True)):
            raw = deepcopy(self.raw)
            raw["cases"]["stale_submission"].update(change)
            self.reject(raw=raw, evidence=observations(raw))
        raw = deepcopy(self.raw)
        raw["unresolved_control"]["manual_review"]["resend_approved"] = True
        self.reject(raw=raw)
        self.reject(data=dict(self.data, kind="target"))

    def test_result_does_not_alias_inputs(self):
        raw = deepcopy(self.raw)
        result = fault_review.review(self.data, raw, self.evidence)
        result["main"]["alerts"]["SIM-F02"].clear()
        result["main"]["dispositions"]["SIM-F08"]["action"] = "changed"
        result["control"]["alerts"].clear()
        result["control"]["manual_review"]["resend_approved"] = True
        self.assertEqual(raw, self.raw)
