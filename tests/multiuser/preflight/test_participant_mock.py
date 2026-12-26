"""SIM-01 participant checks against the existing temporary T02.2 replay."""
from copy import deepcopy
import json
import unittest

import check
import history
from history_mock import A, B, ORIGINAL, OTHER, NEW
from participant_mock import review


class ParticipantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.read(check.HERE / "mock.json")
        cls.replay = history.run()

    def reject(self, *, data=None, replay=None):
        with self.assertRaisesRegex(ValueError, "^Invalid SIM-01 participant evidence$"):
            review(self.data if data is None else data, self.replay if replay is None else replay)

    def test_separate_records_and_independent_views(self):
        inputs = deepcopy((self.data, self.replay))
        records = review(*inputs)
        self.assertEqual(inputs, (self.data, self.replay))
        self.assertEqual(set(records), {A, B})
        self.assertNotEqual(records[A]["record_ref"], records[B]["record_ref"])
        for who, box, old, new, state, prefix in (
                (A, "SIM-BoxA", ORIGINAL, NEW, "bound", "SIM-Copy-A-"),
                (B, "SIM-BoxB", OTHER, ORIGINAL, "conflict", "SIM-Copy-B-")):
            row = records[who]
            self.assertEqual((row["kind"], row["subject"], row["policy"]), ("mock", who, "explicit-history"))
            self.assertIs(row["human_confirmed"], False)
            self.assertEqual((row["channel_ref"], row["original_address"], row["current_address"]), (box, old, new))
            view = row["observed"]
            self.assertEqual(view, row["expected"])
            self.assertIsNot(view, row["expected"])
            self.assertEqual(view["visible_before"], [prefix + "01"])
            self.assertEqual(view["visible_after"], view["visible_before"])
            self.assertEqual(view["visible_final"], [prefix + "01", prefix + "02"])
            self.assertEqual((view["rotation_state"], view["blocked_claim"]), (state, "conflict"))
            self.assertTrue(view["history_unchanged"] and view["old_login_invalidated"])
            other = records[B if who == A else A]["observed"]["visible_final"]
            self.assertEqual(view["hidden_final"], sorted(other + ["SIM-Past-A", "SIM-Past-B", "SIM-Past-A2"]))
        payload = json.dumps(records)
        for field in ("confirmation", "audit_id", "Mock content", "state_sha256"):
            self.assertNotIn(field, payload)

    def test_independence_and_inventory_drift(self):
        for field, value in (("channel_b_ref", "SIM-BoxA"), ("channel_a_ref", "SIM-Owl"),
                             ("independent_control", False), ("participant_b_ref", A),
                             ("stable_nonreused_id", False), ("channel_b_ref", "SIM-Other")):
            data = deepcopy(self.data)
            data["T02.0"][field] = value
            with self.subTest(field=field, value=value):
                self.reject(data=data)
        for key, value in (("kind", "target"), ("inventory_sha256", "0" * 64), ("run_ref", "SIM-02"),
                           ("configured_policy", "verified-email"), ("target_tested", True),
                           ("release_approved", True)):
            self.reject(replay=dict(self.replay, **{key: value}))

    def test_transient_visibility_and_equal_count_swaps(self):
        for index in range(8):
            replay = deepcopy(self.replay)
            owners = replay["policies"]["explicit-history"]["stages"][index]["owners"]
            if index < 3:
                owners["SIM-Past-A"] = B
            else:
                owners["SIM-Copy-A-01"], owners["SIM-Copy-B-01"] = B, A
            with self.subTest(stage=index):
                self.reject(replay=replay)

    def test_mismatched_receipts_and_stale_claims(self):
        for path, value in (
                (("messages", "SIM-Copy-A-01", "owner"), B), (("messages", "SIM-Past-A", "owner"), A),
                (("messages", "SIM-Copy-B-02", "address"), OTHER), (("old_logins_invalidated",), False),
                (("stale_recipient_rejected",), False), (("conflict_before_reassignment",), False),
                (("backups", 1, "history_unchanged"), False), (("blocked_claims", ORIGINAL), "bound"),
                (("audit", 0, "namespace"), "SIM-Other"), (("backups", 1, "before", NEW, "owner"), B),
                (("subjects",), [A, A]), (("routes", NEW, "owner"), B), (("unowned", "isolated"), [])):
            replay = deepcopy(self.replay)
            field = replay["policies"]["explicit-history"]
            for key in path[:-1]:
                field = field[key]
            field[path[-1]] = value
            with self.subTest(path=path):
                self.reject(replay=replay)

    def test_missing_evidence_has_no_partial_record_or_input_echo(self):
        self.reject(replay={"kind": "private-marker"})
        self.reject(replay=dict(self.replay, policies={}))
        self.reject(data={"kind": "private-marker"})


if __name__ == "__main__":
    unittest.main()
