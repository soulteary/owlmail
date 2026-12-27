"""T17.4. A previously accepted delivery must not absorb later unconfirmed attempts."""
from copy import deepcopy
import unittest

import context19
import cold_delta
import delivery_review
from lab import Failure
import qa_delivery
import run
from signoff import _digest


class DeliveryReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.tasks = run.run()["offline"]
        cls.reference = delivery_review.run()

    def verify(self, tasks):
        return qa_delivery.verify(self.data, tasks, reference=self.reference)

    def reject(self, path, value):
        tasks = deepcopy(self.tasks)
        row = tasks
        for key in path[:-1]:
            row = row[key]
        row[path[-1]] = value
        with self.subTest(path=path), self.assertRaises(Failure):
            self.verify(tasks)

    def test_independent_review(self):
        row = self.verify(self.tasks)
        self.assertEqual(row["reviewer_ref"], "SIM-QA")
        self.assertEqual(row["review_sha256"], self.tasks["T16.4"]["review_sha256"])
        self.assertEqual((row["business_notifications"], row["fault_cases"], row["fault_attempts"],
                          row["fault_copies"]), (8, 12, 14, 7))
        self.assertEqual((row["delta_outcome"], row["automatic_resends"], row["user_missing"]), ("unknown", 0, 1))
        self.assertEqual(row["isolated_control"], "SIM-F13-Delivery")
        self.assertNotIn(row["isolated_control"], row["unknown_dispositions"])
        self.assertEqual(len(row["unknown_dispositions"]), 3)

    def test_wrong_queue_or_projection(self):
        for path, value in ((("worker", "queue_ref"), "SIM-Other"), (("projection", "pending"), True),
                            (("ledger", "revision"), 3), (("projection", "state"), "unknown")):
            self.reject(("T16.1", "trace", *path), value)

    def test_receipt_reused(self):
        receipts = self.tasks["T16.2"]["calendar"]["receipts"]
        self.reject(("T16.2", "calendar", "receipts", 2), receipts[0])

    def test_attempt_recovery_diverges(self):
        self.reject(("T16.3", "recovery", "SIM-F10", "attempts"), 2)
        self.reject(("T16.3", "transport", "SIM-F08", "receiver_evidence"), None)
        self.reject(("T16.3", "cases", "SIM-F06", "manual_review", "resend_approved"), True)

    def test_control_stays_unresolved(self):
        self.reject(("T16.3", "transport", "SIM-F13", "receiver_evidence"), "rejected")
        self.reject(("T16.4", "roles", "control", "records"), {"business": {}})
        self.reject(("T16.4", "drill", "control", "switched"), True)

    def test_roles_and_withdrawal(self):
        self.reject(("T16.4", "roles", "records", "independent", "owner_ref"), "SIM-Operations")
        self.reject(("T16.4", "roles", "duty", "stop_owner_ref"), "SIM-Messaging")
        self.reject(("T16.4", "drill", "withdrawal", "migrated_existing"), 1)

    def test_renewed_digests_cannot_authorize_role(self):
        tasks = deepcopy(self.tasks)
        decision, freeze, cold = (tasks[k] for k in ("T16.4", "T17.2", "T17.3"))
        decision["roles"]["human_confirmed"] = True
        decision["review_sha256"] = _digest({k: v for k, v in decision.items() if k != "review_sha256"})
        cold["sources"]["T16.4"] = freeze["sources"]["T16.4"] = _digest(decision)
        freeze["delivery_review_sha256"] = decision["review_sha256"]
        freeze["record_sha256"] = _digest({k: v for k, v in freeze.items() if k != "record_sha256"})
        cold["sources"]["T17.2"] = _digest(freeze)
        cold["freeze_sha256"] = freeze["record_sha256"]
        cold["record_sha256"] = _digest({k: v for k, v in cold.items() if k != "record_sha256"})
        with self.assertRaises(Failure):
            self.verify(tasks)

    def test_mixed_checkpoint(self):
        self.reject(("T17.1", "backup", "restored_state_sha256"), "0" * 64)
        self.reject(("T17.2", "delivery_review_sha256"), "0" * 64)
        self.reject(("T17.3", "model", "checkpoint", "delivery_id"), cold_delta.DELIVERY)

    def test_delta_not_imported(self):
        for k, value in (("automatic_resends", 1), ("delta_attempts", 2), ("imported", True), ("outcome", "accepted")):
            self.reject(("T17.3", "model", "rollback", k), value)

    def test_local_delta_accounting(self):
        first = self.tasks["T16.1"]
        key = first["record"]["delivery_id"]
        snapshot = dict(delivery_ref=key, attempts=1, copies=1, projection_revision=2, upstream_matches=True,
                        ics_sha256=first["ics_sha256"])
        inventory = dict(unrelayed=0, unfinished=0, in_flight=0, accepted_pending=0, unknown=0, accepted=1, attempts=1,
                         blocked_writes=["producer", "relay", "enqueue", "claim", "submission"],
                         queue_ref="SIM-Queue", delivery_ref=key, projection_revision=2)
        delta = dict(copy_id="SIM-Delta-B", delivery_id="SIM-Delta-Delivery", recipient_ref="SIM-B", revision=4,
                     route_ref="SIM-Route-A", outcome="unknown", receiver_evidence="stored",
                     owner_ref="SIM-Operations", storage_owner_ref="SIM-Storage", resend_approved=False,
                     user_available=False, missing_copies=1, missing_attempts=1,
                     raw_sha256="dae3cffe21475459f90b18677b19f1caa3021d156b869308e2842d12e925e197",
                     ics_sha256="b2f58ad6e8c018ebbe8228cbc0501fa930f8eb3f908c738c29df57be2305a443",
                     attempt_sha256="6e666efbbbcf3444b43447d6c57a492c7a3fae5742bfe94582e15c1343249d8a")
        lab = dict(inventory=inventory, recovery=dict(snapshot=snapshot), rollback=dict(snapshot=snapshot), delta=delta)

        def check(observed):
            tasks = {"T16.1": first, "T17.1": dict(snapshot=snapshot)}
            qa_delivery._loopback(self.data["T16.0"], self.data["T17.0"], tasks, observed)

        check(lab)
        for k, value in (("delivery_id", key), ("owner_ref", "SIM-Storage"), ("storage_owner_ref", "SIM-QA"),
                         ("attempt_sha256", "a" * 64), ("resend_approved", True), ("user_available", True)):
            with self.subTest(k=k), self.assertRaises(Failure):
                check(dict(lab, delta=dict(delta, **{k: value})))
        with self.assertRaises(Failure):
            check(dict(lab, inventory=dict(inventory, accepted_pending=1)))
