"""T17.5 stop/retest checks need only the fixed offline inventory."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import context19
import decision_stop as stop
import scope_review


class StopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.row = stop.rehearse(cls.data)

    def test_closed_history_and_duty(self):
        row = self.row
        self.assertEqual(row["stop_owner_ref"], "SIM-Duty")
        self.assertEqual(row["pause_owner_ref"], "SIM-Messaging")
        self.assertEqual(row["reconciliation_owner_ref"], "SIM-Operations")
        self.assertEqual(row["stop_on"], ["identity_or_ownership_drift", "unresolved_delivery", "external_delivery",
                                          "artifact_or_config_drift", "restore_mismatch", "recovery_objective_missed"])
        self.assertEqual(row["public_gate"], "keep_closed")
        self.assertEqual(row["automatic_resends"], 0)
        self.assertIs(row["automatic_resume"], False)
        self.assertIs(row["service_resumed"], False)
        self.assertEqual(row["resume_requires"][-2:], ["independent_review", "new_business_and_operations_decision"])

    def test_reject_other_inventory_and_changed_references(self):
        edited = deepcopy(self.data)
        edited["T17.0"]["stop_owner_ref"] = "SIM-QA"
        with self.assertRaises(ValueError):
            stop.rehearse(edited)
        with patch.object(stop.release_review, "references", return_value={"pending": ["T17"]}), \
                self.assertRaises(ValueError):
            stop.rehearse(self.data)
        with patch.object(stop, "DUTY_SHA256", "0" * 64), self.assertRaises(ValueError):
            stop.rehearse(self.data)

    def test_every_trigger_uses_pinned_scope(self):
        cases = self.row["changes"]
        observed = set()
        for key, group in cases.items():
            for trigger in group["triggers"]:
                self.assertNotIn(trigger, observed)
                observed.add(trigger)
                actual = stop.route([trigger])
                self.assertEqual(actual["areas"], [key])
                self.assertEqual(actual["incidents"], [])
                self.assertEqual(actual["return_to"][-2:], ["T17.4", "T17.5"])
                self.assertEqual(actual["retest"], scope_review.retest_for([stop.ALSO.get(trigger, trigger)]))
        self.assertEqual(len(observed), 30)
        self.assertIn("existing_mailbox_ownership", stop.route(["namespace"])["retest"])

    def test_planned_holds_are_distinct(self):
        for trigger, action, task in (("domain", "pause_new_bindings", "T02.2"),
                                      ("scheduler", "pause_creation_and_claims", "T16.3"),
                                      ("writeback", "reconcile_unknown_and_pending", "T16.4"),
                                      ("configuration", "keep_old_manifest", "T17.2"),
                                      ("target_scale", "remeasure_at_target_scale", "T17.3")):
            row = stop.route([trigger])
            self.assertIn(action, row["actions"])
            self.assertIn(task, row["return_to"])

    def test_every_incident_stops_and_preserves_first(self):
        for key in self.row["stop_on"]:
            result = stop.route([key])
            self.assertEqual(result["incidents"], [key])
            self.assertEqual(result["actions"][:5], ["stop_expansion", "close_affected_ingress",
                                                    "pause_creation_and_claims", "hold_writes",
                                                    "preserve_scene_ledger_and_deltas"])
        self.assertIn("T17.3", stop.route(["recovery_objective_missed"])["return_to"])

    def test_duty_alerts_cannot_reduce_hold(self):
        self.assertEqual(len(self.row["duty_alerts"]), 8)
        for alert, incident in self.row["duty_alerts"].items():
            self.assertEqual(stop.route([alert]), stop.route([incident]))
        self.assertEqual(stop.route(["unexpected_egress"])["areas"], ["identity", "delivery"])
        self.assertIn("T16.4", stop.route(["unexpected_resend"])["return_to"])

    def test_mixed_issues_preserve_order_and_union(self):
        case = self.row["mixed"]
        self.assertEqual(stop.route(["unexpected_egress", "binary", "target_scale", "namespace",
                                    "writeback", "namespace"]), case)
        self.assertEqual(case["areas"], ["identity", "delivery", "candidate", "storage"])
        self.assertEqual(case["return_to"], ["T02.2", "T02.3", "T16.3", "T16.4", "T17.2", "T17.3", "T17.4", "T17.5"])
        self.assertEqual(len(case["retest"]), 11)
        for key in ("actions", "return_to", "retest"):
            self.assertEqual(len(case[key]), len(set(case[key])))

    def test_recheck_cannot_reopen_or_migrate(self):
        for ready in (False, True):
            for action in ("expand", "resume", "resend_unknown", "standalone_multiuser_data", "publish"):
                self.assertEqual(stop.after_stop(action, rechecked=ready), "blocked")
            self.assertEqual(stop.after_stop("standalone_original_data", rechecked=ready),
                             "separate_standalone_scope")
        self.assertEqual(stop.after_stop("submit_for_review", rechecked=False), "await_retest")
        self.assertEqual(stop.after_stop("submit_for_review", rechecked=True), "await_independent_review")

    def test_unknown_or_malformed_inputs(self):
        for events in (None, [], "queue", ("queue",), [False], [1], [{}], ["queue", "private"]):
            with self.assertRaisesRegex(ValueError, "^Invalid SIM-01 stop or recheck$"):
                stop.route(events)
        for action, ready in (("resume", 1), ("resume", "true"), ("private", True), (None, False)):
            with self.assertRaises(ValueError):
                stop.after_stop(action, rechecked=ready)

    def test_repeated_output_independent_and_redacted(self):
        row = stop.rehearse(self.data)
        row["mixed"]["actions"].clear()
        self.assertEqual(stop.rehearse(self.data), self.row)
        text = json.dumps(self.row)
        for marker in ("@", str(context19.REPO), "local-", "BEGIN PRIVATE"):
            self.assertNotIn(marker, text)
