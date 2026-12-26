from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import unittest

import check
import dispatch
from scope_mock import PRIMARY, COMPARISON


class DispatchReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.read(check.HERE / "mock.json")
        cls.tasks = dispatch.run()["tasks"]

    def reject(self, *changes):
        for path, value in changes:
            with self.subTest(path=path):
                tasks = deepcopy(self.tasks)
                obj = tasks
                for key in path[:-1]:
                    obj = obj[key]
                obj[path[-1]] = value
                with self.assertRaises(ValueError):
                    dispatch.reconcile(self.data, tasks["T16.2"], tasks["T16.3"])

    def test_joint_evidence(self):
        self.assertEqual(dispatch.reconcile(self.data, self.tasks["T16.2"], self.tasks["T16.3"]),
                         dict(accepted=5, failed=3, unknown=3, cancelled=1))

    def test_wrong_scope(self):
        self.reject((["T16.2", "run_ref"], "SIM-02"), (["T16.3", "inventory_sha256"], "0"*64),
                    (["T16.2", "live_delivery"], True), (["T16.3", "release_approved"], True))

    def test_notification_linkage(self):
        rows = self.tasks["T16.2"]["policies"]
        self.reject((["T16.2", "policies", PRIMARY, "events", 0, "delivery_ids"], []),
                    (["T16.2", "policies", PRIMARY, "receipts", 0, "recipient"], "b@orchard.test"),
                    (["T16.2", "policies", PRIMARY, "events", 0, "publication_id"],
                     rows[COMPARISON]["events"][0]["publication_id"]),
                    (["T16.3", "cases", "safe_retry", "mail_id"], rows[PRIMARY]["receipts"][0]["mail_id"]))

    def test_clock_and_quantities(self):
        self.reject((["T16.3", "observation_seconds"], 1),
                    (["T16.3", "cases", "safe_retry", "attempt_log", 1, "started"], 29),
                    (["T16.3", "cases", "offline", "timeline", -1, "second"], 179),
                    (["T16.3", "cases", "domain", "external_deliveries"], 1),
                    (["T16.3", "cases", "duplicate_wakeup", "copies"], 2))

    def test_unclear_evidence(self):
        self.reject((["T16.3", "cases", "stale_submission", "receiver_evidence"], "unavailable"),
                    (["T16.3", "cases", "data_lost_received", "attempt_log", 0, "outcome"], "accepted"),
                    (["T16.3", "unresolved_control", "attempt_log"], []),
                    (["T16.3", "unresolved_control", "manual_review", "delivery_id"], "other"),
                    (["T16.3", "unresolved_control", "manual_review", "human_confirmed"], True),
                    (["T16.3", "unresolved_control", "blocked"], False),
                    (["T16.3", "unresolved_control", "isolated"], False))

    def test_cli_rejects_input_without_output(self):
        def fail():
            raise ValueError("private details")
        with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()) as err:
            self.assertEqual(dispatch.cli(["outside.json"], fail), 2)
            self.assertEqual(dispatch.cli([], fail), 1)
        self.assertEqual(output.getvalue(), "")
        self.assertNotIn("private details", err.getvalue())
