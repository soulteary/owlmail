"""Offline checks for the fixed SIM-01 history and its redacted projection."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import context19
import history
from lab import Failure
import policy_matrix as matrix
import signoff


class PolicyMatrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.replay = history.run()
        cls.report = matrix.offline(cls.data)
        cls.primary = cls.report["policies"]["explicit-history"]
        cls.comparison = cls.report["policies"]["verified-email"]

    def test_policy_boundary_and_redaction(self):
        self.assertEqual(self.report["configured_policy"], "explicit-history")
        self.assertEqual(self.report["comparison_only"], "verified-email")
        self.assertEqual(self.report["public_gate"], "keep_closed")
        self.assertFalse(self.primary["comparison_only"])
        self.assertTrue(self.comparison["comparison_only"])
        self.assertEqual((self.primary["continuous_proofs"], self.comparison["continuous_proofs"]), (0, 3))
        for flag in ("target_tested", "pilot_approved", "release_approved"):
            self.assertIs(self.report[flag], False)
        self.assertEqual(self.report["baseline_sha256"], signoff.BASELINE["T02.2"])
        serialized = json.dumps(self.report)
        for text in ("@", str(context19.REPO), "Mock content", "audit_id", "confirmation", "SIM-Proof-"):
            self.assertNotIn(text, serialized)

    def test_exact_visibility_at_eight_checkpoints(self):
        stages = ("before_login", "unverified", "verified", "new_mail_restart",
                  "blocked", "rotated", "reassigned", "reassigned_restart")
        for policy, expected in [
            (self.primary, [(0, 0, 2, 0), (0, 0, 2, 0), (0, 0, 0, 2), (1, 1, 0, 2),
                            (1, 1, 1, 2), (1, 1, 0, 3), (1, 1, 0, 3), (2, 2, 0, 3)]),
            (self.comparison, [(0, 0, 2, 0), (0, 0, 2, 0), (1, 1, 0, 0), (2, 2, 0, 0),
                               (2, 2, 1, 0), (3, 2, 0, 0), (3, 2, 0, 0), (4, 3, 0, 0)]),
        ]:
            self.assertEqual(tuple(policy["stages"]), stages)
            for name, counts in zip(stages, expected):
                row = policy["stages"][name]
                self.assertEqual(tuple(row[k] for k in ("A", "B", "pending", "isolated")), counts)
                self.assertEqual(row["total"], sum(counts))
                for user in ("SIM-A", "SIM-B"):
                    self.assertEqual(row["visible"][user], sorted(k for k, v in row["owners"].items() if v == user))
            self.assertEqual(policy["stages"]["rotated"], policy["stages"]["reassigned"])

    def test_primary_matches_seven_reviewed_samples(self):
        reviewed = signoff.run()["ownership"]
        self.assertEqual(len(self.primary["copies"]), 7)
        for label, sample in reviewed["copies"].items():
            expected = dict(sample)
            expected["route"] = reviewed["routes"][expected.pop("address")]["id"]
            self.assertEqual(self.primary["copies"][label], expected)
            self.assertEqual(self.comparison["copies"][label]["sha256"], expected["sha256"])

    def test_only_future_route_changes_holder(self):
        for policy in (self.primary, self.comparison):
            copies = policy["copies"]
            self.assertEqual(copies["SIM-Copy-A-01"]["route"], copies["SIM-Copy-B-02"]["route"])
            self.assertEqual(copies["SIM-Copy-A-01"]["reopened"], "SIM-A")
            self.assertEqual(copies["SIM-Copy-B-02"]["after"], "not_delivered")
            self.assertEqual(copies["SIM-Copy-B-02"]["reopened"], "SIM-B")
            self.assertNotEqual(copies["SIM-Past-A"]["reopened"], "SIM-B")
            self.assertEqual(policy["routes"]["SIM-Route-B"]["state"], "blocked")
            self.assertEqual([r["revision"] for r in policy["audit"]], [3, 3, 4])

    def test_no_changed_inventory(self):
        other = deepcopy(self.data)
        other["T02.0"]["claim_policy"] = "verified-email"
        with patch.object(history, "run") as replay, self.assertRaises(ValueError):
            matrix.offline(other)
        replay.assert_not_called()

    def test_pin_includes_comparison_and_review_boundary(self):
        for change in (lambda r: r.update(release_approved=True), lambda r: r.update(target_tested=True),
                       lambda r: r.update(configured_policy="verified-email"),
                       lambda r: r["policies"]["verified-email"]["continuity"].pop(),
                       lambda r: r["policies"]["explicit-history"]["audit"].pop()):
            replay = deepcopy(self.replay)
            change(replay)
            with patch.object(history, "run", return_value=replay), self.assertRaises(Failure):
                matrix.offline(self.data)

    def test_reject_swapped_ids_with_correct_counts(self):
        row = deepcopy(self.replay["policies"]["explicit-history"])
        stage = row["stages"][-1]
        stage["owners"].update({"SIM-Copy-A-01": "SIM-B", "SIM-Copy-B-01": "SIM-A"})
        with self.assertRaises(Failure):
            matrix._policy(row, "explicit-history")

    def test_reject_wrong_body_or_retained_proof(self):
        for change in (lambda r: r["messages"]["SIM-Past-A2"].update(sha256="0" * 64),
                       lambda r: r["continuity"].append({"ref": "SIM-Proof-A"}),
                       lambda r: r.update(old_logins_invalidated=False),
                       lambda r: r.update(stale_recipient_rejected=False)):
            row = deepcopy(self.replay["policies"]["explicit-history"])
            change(row)
            with self.assertRaises(Failure):
                matrix._policy(row, "explicit-history")


if __name__ == "__main__":
    unittest.main()
