"""T17.4 offline checks. No lab program, host archive or target required."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import context19
import cross_review as qa
import evidence
from lab import Failure
import qa_packet
import run
from signoff import _digest


class CrossReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.stages = run.run()["offline"]
        cls.stages.pop("T17.5")
        cls.report = cls.stages["T17.4"]

    def test_complete_handoff(self):
        row = self.report
        self.assertEqual(row["sources"], {k: _digest(self.stages[k]) for k in qa.BASE})
        self.assertEqual(len(row["sources"]), 10)
        self.assertEqual(row["evidence_sha256"], _digest(row["sources"]))
        self.assertEqual(row["review_sha256"], _digest({k: v for k, v in row.items() if k != "review_sha256"}))
        self.assertEqual(row["records"], qa._roles(self.data, self.stages))
        self.assertEqual(len(row["records"]), 7)
        self.assertEqual(len(row["blocked_controls"]), 8)
        self.assertEqual(row["identity"]["reviewer_ref"], row["delivery"]["reviewer_ref"])
        self.assertEqual(row["delivery"]["user_missing"], 1)
        self.assertIsNone(row["platform"])
        self.assertIsNone(row["recovery"]["measured"])

    def test_no_signatures_or_target_claim(self):
        row = self.report
        self.assertEqual(row["target"], "not_signed")
        self.assertEqual(row["human_signatures"], [])
        self.assertEqual(row["public_gate"], "keep_closed")
        self.assertEqual(set(row["target_rechecks"]), {"T02.3", "T16.4", "T17.2", "T17.3", "T17.4"})
        for key in ("human_review", "published", "target_tested", "service_resumed", "release_approved",
                    "pilot_approved", "candidate_approved", "deployment_approved"):
            self.assertIs(row[key], False)
        with self.assertRaises(ValueError):
            evidence.target_inventory(row)

    def test_each_missing_task_is_routed_back(self):
        for key in qa.BASE:
            group = dict(self.stages)
            del group[key]
            with self.subTest(key=key), self.assertRaises(qa.ReturnTo) as err:
                qa.review(self.data, group)
            self.assertEqual(err.exception.stage, key)

    def test_foreign_task_and_false_approvals(self):
        for key in ("T17.5", "target"):
            with self.assertRaises(qa.ReturnTo):
                qa._links(self.data, dict(self.stages, **{key: {}}), "offline")
        for key, expected in qa.CLOSED.items():
            value = 0 if expected is False else "unexpected"
            with self.subTest(key=key), self.assertRaises(Failure):
                qa._closed({"nested": [{"roles": {key: value}}]})

    def test_changed_cross_stage_checksums(self):
        for key, fn in (("T02.1", qa._freeze), ("T17.2", qa._recovery)):
            mismatch = dict(qa.BASE, **{key: "0" * 64})
            args = (self.stages, mismatch) if key == "T02.1" else (self.data, self.stages, mismatch)
            with self.assertRaises(Failure):
                fn(*args)

    def test_rehashed_recovery_cannot_grant_approval(self):
        row = deepcopy(self.stages["T17.3"])
        row["deployment_approved"] = True
        row["record_sha256"] = _digest({k: v for k, v in row.items() if k != "record_sha256"})
        group = dict(self.stages, **{"T17.3": row})
        with self.assertRaises(Failure):
            qa._envelope(self.data, group, "T17.3", "offline")
        with self.assertRaises(Failure):
            qa._recovery(self.data, group, qa.BASE)

    def test_reviewer_cannot_replace_operator_or_reuse_record(self):
        for field, value in (("owner_ref", "SIM-QA"), ("record_ref", "SIM-Participant-B")):
            group = deepcopy(self.stages)
            group["T16.4"]["roles"]["records"]["operations"][field] = value
            with self.assertRaises(Failure):
                qa._roles(self.data, group)

    def test_different_roles_and_missing_counts_disagree(self):
        qa_packet._compare(self.report, self.report)
        for section, key in (("delivery", "isolated_control"), ("identity", "routes"),
                             ("recovery", "missing"), ("delivery", "storage_owner_ref")):
            other = deepcopy(self.report)
            other[section][key] = None
            with self.assertRaises(Failure):
                qa_packet._compare(self.report, other)

    def test_archive_pins_and_strict_json(self):
        with TemporaryDirectory() as folder:
            p = Path(folder) / "test.json"
            p.write_text("{}")
            for pin in (qa_packet.MANIFEST, qa_packet.PREVIOUS):
                with self.assertRaises(Failure):
                    qa_packet._read(p, pin)
            for payload in ('{"x":1,"x":2}', '[NaN]', '[1e999]', '{"a":Infinity}'):
                p.write_text(payload)
                with self.assertRaises(ValueError):
                    qa_packet._read(p)

    def test_offline_report_cannot_substitute_for_runtime(self):
        for label in qa_packet.PLATFORMS:
            with self.assertRaises((KeyError, Failure)):
                qa_packet._run(self.data, {"offline": self.stages}, label, {})
            with self.assertRaises(Failure):
                qa_packet._run(self.data, {"offline": self.stages, "loopback": {"platform": label}}, label, {})

    def test_packet_arguments_and_error_redaction(self):
        args = [item for opt in qa_packet.OPTIONS for item in (opt, "private")]
        with patch.object(qa_packet, "assemble", side_effect=ValueError("private")) as build:
            for invalid in ([], args[2:], args[:-2] + args[:2], args[:-1] + ["--target"]):
                with redirect_stderr(StringIO()):
                    self.assertEqual(qa_packet.main(invalid), 2)
            build.assert_not_called()
            with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                self.assertEqual(qa_packet.main(args), 1)
                self.assertEqual(out.getvalue(), "")
                self.assertNotIn("private", err.getvalue())

    def test_refusal_names_only_known_stage(self):
        with patch.object(run, "run", side_effect=qa.ReturnTo("T17.3")), \
                redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(run.main([]), 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("T17.3", err.getvalue())
