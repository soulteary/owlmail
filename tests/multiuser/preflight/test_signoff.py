"""Contract for the complete T02.3 mock review and its decision boundary."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import unittest
from unittest.mock import patch

import check
import history
import identity_mock
import signoff


class SignoffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.read(check.HERE / "mock.json")
        cls.identity = identity_mock.run(cls.data)
        cls.replay = history.run()
        cls.report = signoff.run()

    def test_mock_decision_has_no_approval(self):
        r = self.report
        self.assertEqual(r, json.loads(json.dumps(signoff.run())))
        self.assertEqual((r["kind"], r["task"], r["run_ref"]), ("mock", "T02.3", "SIM-01"))
        self.assertEqual((r["default_mode"], r["public_gate"]), ("standalone", "keep_closed"))
        self.assertIs(r["target_tested"], False)
        self.assertIs(r["release_approved"], False)
        self.assertEqual(r["decision"]["simulation"], "rehearsal_passed")
        self.assertEqual(r["decision"]["target"], "not_signed")
        self.assertEqual(r["decision"]["human_signatures"], [])
        self.assertEqual(r["scope"]["approved_policies"], [])
        self.assertEqual(r["scope"]["excluded_policies"], ["verified-email"])
        self.assertNotIn("Mock content for", json.dumps(r))
        self.assertNotIn('"confirmation"', json.dumps(r))

    def test_evidence_chain_and_ownership_table(self):
        r = self.report
        self.assertEqual(r["source_sha256"], signoff.BASELINE)
        self.assertEqual(r["identity"], self.identity)
        self.assertEqual(len(r["identity"]["cases"]), 32)
        self.assertEqual(len(r["proxy"]["cases"]), 7)
        self.assertEqual([e["revision"] for e in r["ownership"]["audit"]], [3, 3, 4])
        copies = r["ownership"]["copies"]
        self.assertEqual(len(copies), 7)
        for key, row in copies.items():
            self.assertEqual(row["before"], row["after"])
            if key.endswith("-02"):
                self.assertEqual(row["before"], "not_delivered")
            else:
                self.assertEqual(row["reopened"], row["before"])
        for person, record in r["participants"].items():
            expected = sorted(k for k, v in copies.items() if v["reopened"] == person)
            self.assertEqual(record["observed"]["visible_final"], expected)
        self.assertEqual(sum(r["reopened"] == "isolated" for r in copies.values()), 3)

    def test_reject_all_controls_without_mutating_sources(self):
        args = self.data, self.identity, self.replay
        before = deepcopy(args)
        self.assertCountEqual(signoff._negative_controls(*args), [
            "reusable_id", "shared_verification", "self_review", "old_proof_grants_access",
            "timeout_forwarded", "mistaken_claim", "cross_mailbox",
            "missing_reassignment", "comparison_as_proof"])
        self.assertEqual(args, before)
        with patch.object(signoff, "_review", return_value={}), self.assertRaises(ValueError):
            signoff._negative_controls(*args)

    def test_no_unreviewed_evidence_changes(self):
        # Both examples keep counts and owners intact but invalidate a prior result.
        identity = deepcopy(self.identity)
        identity["cases"]["password"]["status"] = 201
        replay = deepcopy(self.replay)
        replay["policies"]["verified-email"]["audit"][2]["audit_id"] = "SIM-Other"
        for i, h in ((identity, self.replay), (self.identity, replay)):
            with self.assertRaisesRegex(ValueError, "evidence changed"):
                signoff._review(self.data, i, h)

    def test_inconsistent_review_records_stop_assembly(self):
        for name, mutate in (
                ("participants", lambda r: r.pop("SIM-B")),
                ("participants", lambda r: r["SIM-A"].update(record_ref=r["SIM-B"]["record_ref"])),
                ("participants", lambda r: r["SIM-A"].update(channel_ref=r["SIM-B"]["channel_ref"])),
                ("participants", lambda r: r["SIM-B"].update(human_confirmed=True)),
                ("participants", lambda r: r["SIM-B"]["observed"].update(visible_final=[])),
                ("proxy", lambda r: r.update(namespace="SIM-Other")),
                ("proxy", lambda r: r.update(checks={})),
                ("scope", lambda r: r.update(domain_wide=True)),
                ("scope", lambda r: r.update(approved_policies=["explicit-history"])),
                ("scope", lambda r: r.update(reviewer_ref=r["identity_owner_ref"]))):
            record = deepcopy(self.report[name])
            mutate(record)
            module = {"participants": signoff.participant_mock, "proxy": signoff.proxy_mock,
                      "scope": signoff.scope_mock}[name]
            with self.subTest(section=name), patch.object(module, "review", return_value=record), \
                    self.assertRaises(ValueError):
                signoff._review(self.data, self.identity, self.replay)

    def test_target_rejected_before_running_replay(self):
        target = check.read(check.HERE / "target.example.json")
        with patch.object(check, "read", return_value=target), patch.object(history, "run") as run, \
                self.assertRaises(ValueError):
            signoff.run()
        run.assert_not_called()

    def test_cli_never_echoes_input_or_a_partial_decision(self):
        for args, code in ((["private-marker"], 2), ([], 1)):
            with patch.object(signoff, "run", side_effect=ValueError("private-marker")) as run, \
                    redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                self.assertEqual(signoff.main(args), code)
                if args:
                    run.assert_not_called()
                self.assertEqual(out.getvalue(), "")
                self.assertNotIn("private-marker", err.getvalue())
