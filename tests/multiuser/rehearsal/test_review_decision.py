"""Check the joint T02.3 decision without a service or a target inventory."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import unittest
from unittest.mock import patch

import context19
import evidence
import lab
import review_decision
import run
import signoff


class ReviewDecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.reference = signoff.run()
        cls.tasks = run.run()["offline"]
        cls.tasks.pop("T16.2")
        cls.tasks.pop("T16.3")
        cls.tasks.pop("T16.4")
        cls.tasks.pop("T17.5")
        cls.tasks.pop("T17.4")
        cls.tasks.pop("T17.3")
        cls.tasks.pop("T17.2")
        cls.report = cls.tasks.pop("T02.3")

    def test_record_binds_both_control_sets_and_all_stages(self):
        report = self.report
        self.assertEqual(report["historical_controls"], self.reference["blocked_controls"])
        self.assertEqual(len(report["historical_controls"]), 9)
        self.assertEqual(len(report["blocked_controls"]), 12)
        self.assertEqual(len(set(report["blocked_controls"] + report["historical_controls"])), 21)
        self.assertEqual(report["sources"]["stages"],
                         {key: signoff._digest(value) for key, value in self.tasks.items()})
        self.assertEqual(report["sources"]["observations_sha256"], signoff._digest(self.tasks))
        self.assertEqual(report, review_decision.review(self.data, self.reference, self.tasks))

    def test_each_changed_observation_requires_review(self):
        for stage in self.tasks:
            tasks = deepcopy(self.tasks)
            tasks[stage]["other_run"] = True
            with self.subTest(stage=stage), self.assertRaises(lab.Failure):
                review_decision.review(self.data, self.reference, tasks)

    def test_no_alternate_reference_or_mode(self):
        with self.assertRaises(lab.Failure):
            review_decision.review(self.data, dict(self.reference, run_ref="SIM-Other"), self.tasks)
        with self.assertRaises(lab.Failure):
            review_decision.review(self.data, self.reference, self.tasks, live=1)
        with self.assertRaises(lab.Failure):
            review_decision.compare(self.report, self.report)

    def test_outer_digest_does_not_replace_role_scope_or_gate_checks(self):
        for change in (
            lambda r: r["sources"]["records"].clear(),
            lambda r: r["sources"].update(scope_sha256="0" * 64),
            lambda r: r["participants"]["SIM-A"]["observed"]["visible_final"].clear(),
            lambda r: r["authorities"]["identity"].update(human_confirmed=True),
            lambda r: r["scope"].update(domain_wide=True),
            lambda r: r["sources"].update(program={}),
            lambda r: r["decision"].update(human_signatures=["SIM-QA"]),
            lambda r: r.update(release_approved=True),
        ):
            with self.subTest(change=change), self.assertRaises(lab.Failure):
                report = deepcopy(self.report)
                change(report)
                del report["review_sha256"]
                report["review_sha256"] = signoff._digest(report)
                review_decision._check_record(report, "offline")

    def test_never_target_evidence(self):
        for row in (self.report, self.report["scope"], self.report["decision"]):
            with self.assertRaises(ValueError):
                evidence.target_inventory(row)

    def test_failed_qa_produces_no_partial_report(self):
        with patch.object(review_decision.scope_review, "review", side_effect=ValueError("private")), \
             redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(run.main([]), 1)
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn("private", err.getvalue())
