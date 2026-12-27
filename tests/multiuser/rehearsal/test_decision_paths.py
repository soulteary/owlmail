"""T17.5. A hypothetical sequence describes requirements and cannot operate the service."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import context19
import decision_paths as paths
from lab import Failure
from signoff import _digest


class DecisionPathsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.result = paths.rehearse(cls.data)

    def test_three_choices_are_closed_even_at_the_last_step(self):
        row = self.result
        self.assertEqual(set(row["choices"]), {"keep_closed", "limited_pilot", "public_open"})
        self.assertEqual(row["choices"]["keep_closed"], ["written_choice"])
        self.assertEqual(row["human_signatures"], [])
        self.assertEqual(row["public_gate"], "keep_closed")
        self.assertIs(row["hypothetical"], True)
        for key in ("candidate_approved", "pilot_approved", "release_approved", "deployment_approved",
                    "target_tested", "published"):
            self.assertIs(row[key], False)
        self.assertNotIn("@", json.dumps(row))
        self.assertNotIn("SIM-LabOnly", json.dumps(row))

    def test_boundaries_of_each_hypothetical_prefix(self):
        expected = {"keep_closed": None, "candidate_only": "written_choice", "pilot_choice": "pilot_scope",
                    "pilot_only": None, "public_choice": "pilot_scope", "a01_complete": "distribution_record",
                    "distribution_only": "release_verification", "deployment_only": "pair_check",
                    "scoped_rollout": None}
        self.assertEqual({k: v["would_require_next"] for k, v in self.result["scenarios"].items()}, expected)
        for row in self.result["scenarios"].values():
            steps = row["hypothetical_steps"]
            records = self.result["hypothetical_requirements"][row["choice"]][:len(steps)]
            self.assertEqual(steps, [r["step"] for r in records])
            self.assertEqual(_digest(records), row["requirements_sha256"])
            self.assertIs(row["hypothetical"], True)
        self.assertNotIn("distribution_record", self.result["choices"]["limited_pilot"])
        self.assertNotIn("deployment_record", self.result["scenarios"]["distribution_only"]["hypothetical_steps"])

    def test_pilot_and_expansion_boundaries(self):
        rows = self.result["hypothetical_requirements"]["public_open"]
        rules = {r["step"]: r["requires"] for r in rows}
        for key in ("pilot_scope", "pilot_deployment", "login_check", "business_delivery"):
            self.assertEqual(rules[key], ["SIM-A", "SIM-B"])
        self.assertLess(paths.PILOT.index("login_check"), paths.PILOT.index("business_delivery"))
        self.assertIn("withdrawal", rules["a01_completion"])
        self.assertIn("no_open_blockers", rules["a01_completion"])
        self.assertEqual([r["step"] for r in rows[-3:]], ["pair_check", "group_check", "scope_check"])
        for r in rows[-3:]:
            self.assertEqual(r["requires"][-5:], ["login", "delivery", "backlog", "quota", "alerts"])
        self.assertEqual(rules["deployment_record"], ["SIM-A", "SIM-B", "SIM-Group", "SIM-Bounded-Scope"])

    def test_no_skipped_or_reordered_step(self):
        for choice, rows in self.result["hypothetical_requirements"].items():
            for index in range(len(rows) - 1):
                without = rows[:index] + rows[index + 1:]
                swapped = rows[:index] + [rows[index + 1], rows[index]] + rows[index + 2:]
                for bad in (without, swapped):
                    with self.subTest(choice=choice, gap=index), self.assertRaises(Failure):
                        paths._check(self.data, choice, bad)
            for bad in ([], rows + [rows[-1]], rows[0]):
                with self.assertRaises(Failure):
                    paths._check(self.data, choice, bad)

    def test_wrong_role_evidence_or_context(self):
        expected = {"qa": "SIM-QA", "maintainer": "SIM-Maintainer", "release": "SIM-Release",
                    "deployment": "SIM-Deploy"}
        self.assertEqual(self.result["roles"], expected)
        records = self.result["hypothetical_requirements"]["public_open"]
        for index, row in enumerate(records):
            for field, replacement in (("hypothetical", 1), ("branch_sha256", "0" * 64), ("requires", []),
                                       ("role_ref", "SIM-CI"), ("signature", "unexpected")):
                bad = list(records)
                bad[index] = dict(row, **{field: replacement})
                with self.subTest(step=index, field=field), self.assertRaises(Failure):
                    paths._check(self.data, "public_open", bad)

    def test_scope_change_and_foreign_choice(self):
        for area, key in (("common", "config_ref"), ("T02.0", "participant_b_ref"), ("T02.0", "domain_ref"),
                          ("T02.0", "claim_policy"), ("T17.0", "release_owner_ref")):
            other = deepcopy(self.data)
            other[area][key] = "SIM-Other"
            with self.subTest(area=area, key=key), self.assertRaises(ValueError):
                paths.rehearse(other)
        with self.assertRaises(Failure):
            paths._requirements(self.data, "automatic")

    def test_record_reuse_is_not_a_transition(self):
        records = self.result["hypothetical_requirements"]
        for choice in ("limited_pilot", "public_open"):
            other = "public_open" if choice == "limited_pilot" else "limited_pilot"
            rows = records[choice]
            with self.assertRaises(Failure):
                paths._check(self.data, choice, [records[other][0]] + rows[1:])
        blocked = self.result["blocked_controls"]
        self.assertEqual(len(set(blocked)), 16)
        self.assertIn("release_as_deployer", blocked)
        self.assertIn("wider_pilot", blocked)

    def test_no_external_action_or_shared_result_state(self):
        data = deepcopy(self.data)
        with patch("socket.socket", side_effect=AssertionError), patch("subprocess.Popen", side_effect=AssertionError):
            row = paths.rehearse(data)
            row["choices"]["limited_pilot"].clear()
            row["hypothetical_requirements"]["public_open"][0]["requires"].clear()
            self.assertEqual(self.result, paths.rehearse(data))
        self.assertEqual(data, self.data)
