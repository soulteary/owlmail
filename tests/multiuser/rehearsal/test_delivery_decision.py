"""Exercise T16.4 with the fixed offline fixture. No checkout of the upstream projects is needed."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import unittest
from unittest.mock import patch

import context19
import authority
import delivery_decision as decision
import delivery_review
import evidence
import lab
import run
from signoff import _digest


class DeliveryDecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.tasks = run.run()["offline"]
        cls.reference = delivery_review.run()
        cls.record = cls.tasks["T16.4"]
        cls.packet = {k: v for k, v in cls.record.items() if k not in ("roles", "evidence_sha256", "review_sha256")}

    def test_review_binds_the_current_series_and_the_historical_withdrawal(self):
        record = self.record
        self.assertEqual(record["sources"]["stages"], {
            key: _digest(self.tasks[key]) for key in ("T02.3", "T16.1", "T16.2", "T16.3")})
        self.assertEqual(record["sources"]["reference_sha256"], _digest(self.reference))
        self.assertEqual(record["sources"]["config_sha256"], _digest(self.data["T16.0"]))
        self.assertIsNone(record["sources"]["program"])
        self.assertEqual(record["summary"]["business"], dict(events=6, notifications=8, ics=8,
                                                              control_messages=1, control_copies=2))
        self.assertEqual(record["summary"]["dispositions"], self.reference["dispositions"])
        self.assertEqual(record["drill"]["withdrawal"], self.reference["withdrawal"])
        self.assertEqual(record["evidence_sha256"], _digest(self.packet))
        for role in record["roles"]["records"].values():
            self.assertEqual(role["evidence_sha256"], _digest(self.packet))
        decision._verify_prior(self.data, self.reference, self.packet, record)

    def test_no_approval_switch_or_target_claim(self):
        self.assertEqual(self.record["target"], "not_signed")
        self.assertEqual(self.record["human_signatures"], [])
        self.assertEqual(self.record["public_gate"], "keep_closed")
        self.assertEqual(self.record["roles"]["control"]["records"], {})
        for flag in ("live_switch", "target_source_verified", "target_tested", "release_approved", "pilot_approved"):
            self.assertIs(self.record[flag], False)
        with self.assertRaises(ValueError):
            evidence.target_inventory(self.record)

    def test_missing_or_inconsistent_upstream_evidence_never_opens_a_drill(self):
        for change in (
            lambda r: r["T02.3"]["sources"]["stages"].clear(),
            lambda r: r["T16.1"].update(attempts=2),
            lambda r: r["T16.2"]["calendar"]["counts"].update(notifications=16),
            lambda r: r["T16.3"]["transport"]["SIM-F10"].update(mode="loopback"),
            lambda r: r["T16.3"]["recovery"]["SIM-F05"].update(archived=False),
            lambda r: r["T16.3"]["review"]["control"].update(blocked=False),
            lambda r: r["T16.3"]["cases"]["SIM-F06"].update(state="accepted"),
        ):
            tasks = deepcopy(self.tasks)
            change(tasks)
            with self.subTest(change=change), patch.object(decision.withdrawal, "rehearse") as start:
                with self.assertRaises(lab.Failure):
                    decision.review(self.data, self.reference, tasks)
                start.assert_not_called()

    def test_changed_historical_inputs_require_new_review(self):
        with self.assertRaises(lab.Failure):
            decision.review(self.data, dict(self.reference, target_source_verified=True), self.tasks)
        with patch.object(decision.check, "read", return_value={"gorge": "SIM-Other"}), self.assertRaises(lab.Failure):
            decision._pins()

    def test_profile_and_controls_must_match_the_platform_independent_record(self):
        # Even a valid profile digest cannot stand in for an unchanged profile.
        identity = deepcopy(self.tasks["T02.3"])
        settings = authority._profile_record()
        identity["authorities"]["proxy"]["downstream"] = settings
        with self.assertRaises(lab.Failure):
            decision._local_context(identity, settings)
        common = dict(identity, review_sha256=None, sources=dict(identity["sources"], program=None))
        with patch.object(decision, "LOCAL_IDENTITY", _digest(common)):
            decision._local_context(identity, settings)
            with self.assertRaises(lab.Failure):
                decision._local_context(identity, dict(settings, loopback_only=False))
            identity["blocked_controls"] = []
            with self.assertRaises(lab.Failure):
                decision._local_context(identity, settings)

    def test_outer_checksum_cannot_replace_role_or_pause_checks(self):
        for change in (
            lambda r: r["roles"]["records"]["independent"].update(owner_ref="SIM-Operations"),
            lambda r: r["roles"]["records"]["business"].update(evidence_sha256="0" * 64),
            lambda r: r["roles"]["control"].update(blocked=False),
            lambda r: r["drill"]["resume"].update(pending_after_drain=1),
            lambda r: r["drill"]["withdrawal"].update(migrated_existing=1),
            lambda r: r.update(live_switch=True),
            lambda r: r["sources"]["historical_pins"].clear(),
        ):
            prior = deepcopy(self.record)
            change(prior)
            del prior["review_sha256"]
            prior["review_sha256"] = _digest(prior)
            with self.subTest(change=change), self.assertRaises((ValueError, lab.Failure)):
                decision._verify_prior(self.data, self.reference, self.packet, prior)

    def _observations(self):
        expected = self.tasks["T16.3"]
        transport = deepcopy(expected["transport"])
        checks, receipts = [], {}
        for key, row in sorted(transport.items()):
            if key == "SIM-F13":
                continue
            row["mode"] = "loopback"
            for attempt, signal in enumerate(row["signals"], 1):
                add = signal.startswith("data_250")
                if add:
                    receipts[row["delivery_id"]] = dict(copy_id=row["copy_ids"][0],
                                                        body_sha256=row["body_sha256"], ics_sha256=row["ics_sha256"])
                checks.append(dict(case_id=key, attempt=attempt, new_copies=int(add), total=len(receipts)))
        receiver = dict(connect_results=["connect_timeout", "connect_refused"], checkpoints=checks, receipts=receipts,
                        fresh_store=True, smtp_only_status=401, stopped_store_matches=True, restart_matches=True,
                        control_connected=False, temporary_data_removed=True)
        return dict(expected, source="loopback", sources={}, receiver=receiver, transport=transport)

    def test_recheck_receipts_attempts_and_pre_smtp_results(self):
        local = self._observations()
        decision._receiver(self.tasks["T16.3"], local, {})
        for change in (
            lambda r: r["receiver"]["receipts"].pop("SIM-F07-Delivery"),
            lambda r: r["receiver"]["receipts"]["SIM-F06-Delivery"].update(ics_sha256="0" * 64),
            lambda r: r["receiver"]["checkpoints"].pop(),
            lambda r: r["receiver"].update(connect_results=["connect_timeout", "data_reply_lost"]),
            lambda r: r["receiver"].update(control_connected=True),
            lambda r: r["receiver"].update(restart_matches=1),
            lambda r: r["transport"]["SIM-F13"].update(mode="loopback"),
            lambda r: r["sources"].update(business_sha256="0" * 64),
        ):
            altered = deepcopy(local)
            change(altered)
            with self.subTest(change=change), self.assertRaises(lab.Failure):
                decision._receiver(self.tasks["T16.3"], altered, {})

    def test_failed_drill_has_no_summary_or_private_output(self):
        with patch.object(decision.withdrawal, "rehearse", side_effect=ValueError("private")), \
             redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(run.main([]), 1)
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn("private", err.getvalue())
