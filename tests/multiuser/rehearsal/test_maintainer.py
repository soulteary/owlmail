"""T17.5. A complete SIM-01 review cannot issue a deployment or release decision."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import context19
import cross_review as qa
import decision_packet as packet
import evidence
from lab import Failure
import maintainer
import qa_packet
import run
from signoff import _digest


class DecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.offline = run.run()["offline"]
        cls.row = cls.offline["T17.5"]
        cls.written = cls.row["written"]

    def test_mock_only(self):
        row = self.row
        self.assertEqual((row["task"], row["batch"], row["kind"], row["source"]), ("T17.5", 28, "mock", "offline"))
        self.assertEqual(row["decision_sha256"], _digest({k: v for k, v in row.items() if k != "decision_sha256"}))
        self.assertEqual(row["review_sha256"], self.offline["T17.4"]["review_sha256"])
        self.assertEqual(row["evidence_sha256"], self.offline["T17.4"]["evidence_sha256"])
        self.assertEqual(row["stop"]["duty_sha256"], self.offline["T16.4"]["roles"]["duty_sha256"])
        self.assertIsNone(row["platform"])
        self.assertEqual(row["public_gate"], "keep_closed")
        for key in ("candidate_approved", "pilot_approved", "release_approved", "deployment_approved",
                    "target_tested", "human_review", "published", "resend_approved", "import_approved",
                    "service_resumed", "ingress_reopened", "live_switch"):
            self.assertIs(row[key], False)
        with self.assertRaises(ValueError):
            evidence.target_inventory(row)

    def test_independent_empty_scopes(self):
        common = packet._common(self.row)
        records = common["authorization_records"]
        self.assertEqual(set(records), {"candidate", "pilot", "release", "deployment"})
        self.assertTrue(all(v["scope"] == [] and v["status"] == "not_granted" for v in records.values()))
        self.assertEqual(common["target_signoffs"], dict.fromkeys(("T02", "T16", "T17"), "not_signed"))
        self.assertEqual(common["follow_up"], dict.fromkeys(("A01", "A02"), "await_explicit_approval"))
        self.assertEqual(common["choice"], "keep_closed")
        self.assertEqual(common["delta"]["user_missing"], 1)
        self.assertEqual(common["isolated_control"]["action"], "isolate_and_block")
        self.assertEqual(len({r["record_sha256"] for r in self.written["authorization_records"].values()}), 4)
        self.assertNotIn("hypothetical_paths", common)

    def test_rehashed_authorizations_and_expansion_rejected(self):
        for purpose in maintainer.OWNERS:
            for change in ({"scope": ["SIM-A"]}, {"status": "granted"}, {"human_signatures": ["SIM-QA"]},
                           {"review_sha256": "0" * 64}, {"purpose": "other"}):
                row = deepcopy(self.row)
                record = row["written"]["authorization_records"][purpose]
                record.update(change)
                record["record_sha256"] = _digest({k: v for k, v in record.items() if k != "record_sha256"})
                with self.subTest(purpose=purpose, change=change), self.assertRaises(Failure):
                    packet._common(row)

    def test_bad_duty_or_scope_rejected(self):
        def check(row, duty):
            return maintainer._resolution(self.data, row["handoff"], row["hypothetical_paths"], row["stop"], duty)

        with self.assertRaises(Failure):
            check(self.row, "0" * 64)
        for path, key, value in ((("hypothetical_paths", "scope"), "participants", ["SIM-A"]),
                                  (("hypothetical_paths", "roles"), "deployment", "SIM-Release"),
                                  (("stop",), "automatic_resume", True), (("handoff",), "user_missing", 0)):
            row = deepcopy(self.row)
            dest = row
            for part in path:
                dest = dest[part]
            dest[key] = value
            with self.subTest(key=key), self.assertRaises(Failure):
                check(row, row["stop"]["duty_sha256"])

    def test_promoting_a_hypothetical_choice_is_rejected(self):
        refs = {"identity_reference": run.signoff.run(), "delivery_reference": run.delivery_review.run()}
        for choice in ("limited_pilot", "public_open"):
            row = deepcopy(self.row)
            row["written"]["choice"] = choice
            row["decision_sha256"] = _digest({k: v for k, v in row.items() if k != "decision_sha256"})
            with self.subTest(choice=choice), self.assertRaises(qa.ReturnTo) as err:
                maintainer.verify(self.data, dict(self.offline, **{"T17.5": row}), **refs)
            self.assertEqual(err.exception.stage, "T17.5")

    def test_older_packet_reader_rejects_partial_decision(self):
        stub = {"uid": 1000, "gid": 1000, "platform": "linux/arm64", "T17.4": {}}
        report = dict(schema_version=1, kind="mock", claim_policy="explicit-history", inventory_sha256=qa.FIXTURE_SHA256,
                      environment_ref="SIM-Orchard", run_ref="SIM-01", public_gate="keep_closed", pilot_approved=False,
                      target_tested=False, release_approved=False, offline=self.offline, loopback=stub)
        with self.assertRaises(qa.ReturnTo):
            qa_packet._run(self.data, report, "linux/arm64", {})

    def test_no_reuse_of_prior_backup(self):
        def fixture(value):
            return {"T17.2": dict(record_sha256=value, observed_program={"x": 1}),
                    "T17.3": dict(record_sha256=value, lab=dict(backup=dict(archive_sha256=value,
                                                                           manifest_sha256=value))),
                    "T17.4": dict(review_sha256=value)}
        earlier = fixture("old")
        packet._fresh(earlier, fixture("new"))
        for key in ("T17.2", "T17.3", "T17.4"):
            with self.assertRaises(Failure):
                packet._fresh(earlier, dict(fixture("new"), **{key: earlier[key]}))
        for key in ("archive_sha256", "manifest_sha256"):
            changed = fixture("new")
            changed["T17.3"]["lab"]["backup"][key] = "old"
            with self.assertRaises(Failure):
                packet._fresh(earlier, changed)

    def test_wrong_packet_bytes_or_record_type(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample"
            p.write_text(json.dumps(self.row))
            for pin in (packet.PACKET, packet.REPORT):
                with self.assertRaises(Failure):
                    qa_packet._read(p, pin)

    def test_no_partial_or_target_input(self):
        args = [v for key in packet.OPTIONS for v in (key, "private")]
        with patch.object(packet, "assemble", side_effect=ValueError("private")) as build:
            for invalid in ([], args[:-2], args[:-2] + args[:2], args[:-1] + ["--target"]):
                with redirect_stderr(StringIO()):
                    self.assertEqual(packet.main(invalid), 2)
            build.assert_not_called()
            with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                self.assertEqual(packet.main(args), 1)
                self.assertEqual(out.getvalue(), "")
                self.assertNotIn("private", err.getvalue())
