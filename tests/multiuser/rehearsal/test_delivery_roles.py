"""Review different synthetic role records over the same fixed SIM-01 evidence."""
from copy import deepcopy
import json
import unittest

import context19
import delivery_review
import delivery_roles
import signoff


class DeliveryRoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = delivery_review.run()
        cls.inputs = (context19.load(), cls.reference, signoff._digest(["SIM-01", cls.reference]))
        cls.result = delivery_roles.rehearse(*cls.inputs)

    def reject(self, path, value):
        item = deepcopy(self.result)
        target = item
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        with self.subTest(path=path), self.assertRaisesRegex(ValueError, "^Invalid SIM-01 delivery role review$"):
            delivery_roles.verify(*self.inputs, item)

    def test_shared_results_and_independent_records(self):
        result = json.loads(json.dumps(self.result, sort_keys=True))
        self.assertIsNone(delivery_roles.verify(*self.inputs, result))
        records = result["records"]
        self.assertEqual({k: v["owner_ref"] for k, v in records.items()},
                         dict(business="SIM-Business", operations="SIM-Operations", independent="SIM-QA"))
        self.assertEqual(len({v["record_ref"] for v in records.values()}), 3)
        for key, row in records.items():
            self.assertEqual(row["role"], key)
            self.assertEqual(row["duty_sha256"], signoff._digest(result["duty"]))
            self.assertEqual(row["evidence_sha256"], self.inputs[2])
            self.assertEqual(row["reference_sha256"], signoff._digest(self.reference))
            self.assertIs(row["human_confirmed"], False)
        self.assertEqual(records["independent"]["observations"]["reviewed_sha256"],
                         {k: signoff._digest(records[k]) for k in ("business", "operations")})
        self.assertEqual(records["business"]["observations"]["claim_policy"], "explicit-history")
        self.assertEqual(records["operations"]["observations"]["future_only"], ["SIM-Future-Legacy"])
        self.assertEqual(records["operations"]["observations"]["retained_native"],
                         sorted(self.reference["withdrawal"]["inventory"]))
        self.assertEqual(len(set(result["blocked_checks"])), 12)
        self.assertNotIn("@", json.dumps(result))

    def test_no_signatures_or_live_permissions(self):
        self.assertEqual(self.result["human_signatures"], [])
        self.assertEqual(self.result["target"], "not_signed")
        self.assertEqual(self.result["public_gate"], "keep_closed")
        for key in ("target_tested", "human_confirmed", "live_switch", "pilot_approved", "release_approved"):
            self.assertIs(self.result[key], False)
            self.reject((key,), True)
        self.reject(("human_signatures",), ["SIM-Operations"])
        self.reject(("records", "operations", "human_confirmed"), 0)
        self.reject(("records", "business", "observations", "resend_approved"), True)

    def test_reject_absent_swapped_and_conflicting_roles(self):
        for role in self.result["records"]:
            records = deepcopy(self.result["records"])
            del records[role]
            self.reject(("records",), records)
        for owner in ("SIM-Business", "SIM-Operations", "SIM-Messaging", "SIM-Duty"):
            self.reject(("records", "independent", "owner_ref"), owner)
        self.reject(("records", "business", "record_ref"), "SIM-T16-Operations")
        self.reject(("records", "business"), self.result["records"]["operations"])

    def test_reject_changed_reference_or_digest(self):
        data, ref, digest = self.inputs
        for digest_input in ("", "0" * 64, digest.upper(), digest[:-1], digest + "\n", 1, None):
            with self.subTest(value=digest_input), self.assertRaises(ValueError):
                delivery_roles.rehearse(data, ref, digest_input)
        for change in (dict(human_signatures=["SIM-QA"]), dict(target_source_verified=True),
                       dict(unresolved=["SIM-F06-Delivery"]), dict(quarantined_control=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                delivery_roles.rehearse(data, dict(ref, **change), digest)
        with self.assertRaises(ValueError):
            delivery_roles.rehearse(dict(data, kind="target"), ref, digest)
        other = delivery_roles.rehearse(data, ref, signoff._digest(["SIM-Other"]))
        self.reject(("records", "operations"), other["records"]["operations"])
        with self.assertRaises(ValueError):
            delivery_roles.verify(*self.inputs, other)

    def test_modified_review_cannot_be_rebound_by_editing_reviewer_digest(self):
        records = deepcopy(self.result["records"])
        records["operations"]["observations"]["retained_native"].remove("SIM-F10-Delivery")
        reviewed = records["independent"]["observations"]["reviewed_sha256"]
        reviewed["operations"] = signoff._digest(records["operations"])
        self.reject(("records",), records)
        self.reject(("records", "business", "config_ref"), "SIM-Config2")
        self.reject(("records", "independent", "run_ref"), "SIM-02")
        self.reject(("records", "independent", "observations", "unresolved"), ["SIM-F07-Delivery"])

    def test_hold_never_receives_role_records(self):
        hold = self.result["control"]
        self.assertEqual(hold["delivery_id"], "SIM-F13-Delivery")
        self.assertEqual(hold["records"], {})
        self.assertTrue(hold["blocked"] and hold["isolated"])
        self.assertEqual(hold["action"], "isolate_and_block")
        self.assertIs(hold["resend_approved"], False)
        self.reject(("control", "blocked"), False)
        self.reject(("control", "records"), self.result["records"])
        self.reject(("control", "disposition"), "confirmed_not_received")
        self.reject(("control", "resend_approved"), True)
        self.reject(("records", "operations", "observations", "unknown", hold["delivery_id"]), "unresolved")

    def test_duty_handoff_and_stop_conditions(self):
        self.assertEqual(self.result["monitor"], self.reference["monitor"])
        duty = self.result["duty"]
        self.assertEqual(duty["stop_owner_ref"], "SIM-Duty")
        self.assertEqual(duty["pause_creation_and_claims"], "SIM-Messaging")
        self.assertEqual(duty["preserve_ledger_and_check_receipts"], "SIM-Operations")
        self.assertIn("unresolved_delivery", duty["stop_on"])
        self.assertIn("clear_pending_writeback", duty["resume_requires"])
        self.assertEqual(duty["retest"], ["T16", "T17_delivery_restart_reconciliation"])
        self.assertIs(duty["automatic_resume"], False)
        self.reject(("duty", "automatic_resume"), True)
        self.reject(("duty", "retest"), ["T16"])
        self.reject(("duty", "stop_on"), [])
        self.reject(("monitor", "queue_lease_projection"), "SIM-QA")

    def test_mutable_fields_do_not_leak_between_runs(self):
        before = deepcopy(self.inputs)
        packet = delivery_roles.rehearse(*self.inputs)
        packet["monitor"].clear()
        packet["records"]["independent"]["observations"]["unresolved"].append("SIM-F08-Delivery")
        packet["duty"]["retest"].clear()
        self.assertEqual(self.inputs, before)
        self.assertEqual(delivery_roles.rehearse(*self.inputs), self.result)
