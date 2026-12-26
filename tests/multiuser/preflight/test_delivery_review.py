from copy import deepcopy
import unittest

import check
import delivery_review
import dispatch


class DeliveryReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.read(check.HERE / "mock.json")
        cls.report = dispatch.run()

    def test_future_only(self):
        result = delivery_review.review(self.data, self.report)
        switch = result["withdrawal"]
        self.assertEqual(len(switch["inventory"]), 4)
        self.assertEqual(switch["inventory"].keys(), switch["settled"].keys())
        self.assertTrue(all(row["owner"] == "native" for row in switch["settled"].values()))
        self.assertEqual(switch["future"], {"SIM-Future-Legacy": "legacy"})
        self.assertFalse(switch["live_switch"])
        self.assertFalse(result["human_signatures"])
        self.assertEqual(len(result["dispositions"]), 3)
        self.assertEqual(result["target"], "not_signed")

    def test_scope(self):
        for field, value in [("target_tested", True), ("environment_ref", "other"), ("fault_outcomes", {})]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                delivery_review.review(self.data, dict(self.report, **{field: value}))

    def test_no_implicit_resend_or_approval(self):
        for field, value in [("resend_approved", True), ("action", "retry"), ("human_confirmed", True),
                             ("operations_ref", "SIM-Other")]:
            draft = deepcopy(self.report)
            row = draft["tasks"]["T16.3"]["cases"]["data_lost_not_received"]
            row["manual_review"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                delivery_review.review(self.data, draft)

    def test_lost_checkpoint(self):
        draft = deepcopy(self.report)
        row = draft["tasks"]["T16.3"]["cases"]["writeback_interrupted"]
        for step in row["timeline"]:
            if step["event"] == "php_unavailable":
                step["projection_pending"] = False
        with self.assertRaises(ValueError):
            delivery_review.review(self.data, draft)

    def test_no_pending_projection(self):
        draft = deepcopy(self.report)
        draft["tasks"]["T16.3"]["cases"]["writeback_interrupted"]["projection_pending"] = True
        with self.assertRaises(ValueError):
            delivery_review.review(self.data, draft)
