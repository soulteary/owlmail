"""T17.2 offline regression tests. No Go, listener, Podman or actual program required."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import context19
import evidence
import freeze
import freeze_load
import freeze_manifest
import lab
import run
from signoff import _digest


class FreezeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.tasks = run.run()["offline"]

    def test_offline_has_no_observed_program_or_approval(self):
        record = self.tasks["T17.2"]
        self.assertEqual(record["record_sha256"], _digest({k: v for k, v in record.items() if k != "record_sha256"}))
        self.assertEqual(record["sources"], {k: _digest(self.tasks[k]) for k in freeze.TASKS})
        self.assertEqual(record["sources"]["T16.4"], _digest(self.tasks["T16.4"]))
        self.assertEqual(record["delivery_review_sha256"], self.tasks["T16.4"]["review_sha256"])
        self.assertIsNone(record["observed_program"])
        self.assertIsNone(record["load_result"])
        self.assertEqual(record["public_gate"], "keep_closed")
        for k in ("target_tested", "release_candidate_frozen", "pilot_approved", "published", "release_approved"):
            self.assertIs(record[k], False)
        with self.assertRaises(ValueError):
            evidence.target_inventory(record)

    def test_historical_texts_and_executables_are_separate(self):
        record = self.tasks["T17.2"]
        fixture = record["historical"]["fixture_pair"]
        self.assertIs(fixture["executable"], False)
        self.assertIs(fixture["oci"], False)
        pins = {s for row in record["lab_profile"]["expected_pairs"].values() for s in row.values()}
        self.assertEqual(len(pins | {fixture["candidate_sha256"], fixture["gated_sha256"]}), 6)
        self.assertEqual(record["lab_profile"]["build_tags"], [])

    def test_different_stage_stops_freeze(self):
        for stage in freeze.TASKS:
            changed = dict(self.tasks)
            changed[stage] = dict(changed[stage], source="changed")
            with self.subTest(stage=stage), self.assertRaises(lab.Failure):
                freeze.offline(self.data, changed)

    def test_changed_comparison_profile_is_rejected(self):
        with patch.object(freeze.check, "read", return_value={"unexpected": True}), self.assertRaises(lab.Failure):
            freeze.profile()

    def test_changed_offline_record_does_not_run_load(self):
        stages = deepcopy(self.tasks)
        stages["T17.2"]["lab_profile"]["build_tags"].append("multiuser_rehearsal")
        with patch.object(freeze_load, "exercise") as start, self.assertRaises(lab.Failure):
            freeze.live(None, None, self.data, {}, stages, {})
        start.assert_not_called()

    def test_load_plan_is_bounded_and_not_capacity_evidence(self):
        plan = freeze_load.plan()
        self.assertEqual((plan["transactions"], plan["copies"], plan["bytes_per_attachment"]), (8, 16, 65536))
        self.assertFalse(plan["target_capacity_verified"])
        self.assertFalse(plan["threshold_supplied"])
        payloads = []
        class Client:
            def deliver(self, addresses, label, attachment):
                payloads.append((tuple(addresses), label, attachment))
        for i in range(4):
            labels, elapsed = freeze_load._wave(Client(), i)
            self.assertEqual(len(labels), len(elapsed))
        self.assertEqual(len({value for _, _, value in payloads}), 8)
        self.assertTrue(all(len(addresses) == 2 and len(value) == 65536 for addresses, _, value in payloads))

    def test_count_alone_does_not_prove_attachment_or_ownership(self):
        class Client:
            def mailbox(self, user, **kwargs):
                return {"SIM-X": {"read": False, "id": "same"}}

            def http(self, method, path, **kwargs):
                return b"changed"

            def get(self, path, **kwargs):
                return {"attachments": [{"fileName": "proof.bin", "generatedFileName": "sample"}]}
        with self.assertRaises(lab.Failure):
            freeze_load._check(Client(), ["SIM-X"])
        with patch.object(Client, "http", return_value=freeze_load._sample("SIM-X")), self.assertRaises(lab.Failure):
            freeze_load._check(Client(), ["SIM-X"])

    def test_incomplete_sample_stops_report(self):
        sample = dict(freeze_load.plan(), restart_matches=True, checked_copies=16, cross_read_status=404,
                      temporary_data_removed=True, per_wave_mail_bytes=[n * 262144 for n in (1, 2, 3, 4)],
                      max_mail_bytes_sampled=1048576,
                      submission_us=[5] * 8, max_submission_us=5)
        with patch.object(freeze, "_program", return_value={}), patch.object(freeze_load, "exercise", return_value=sample):
            record = freeze.live(None, None, self.data, {}, self.tasks, self.tasks)
            self.assertEqual(record["load_result"], sample)
        for change in (dict(checked_copies=15), dict(checked_copies=16.0), dict(submission_us=[]),
                       dict(target_tested=True), dict(per_wave_mail_bytes=[1, 2, 3, 1048576]), dict(max_submission_us=7),
                       dict(cross_read_status=200), dict(restart_matches=False), dict(target_capacity_verified=True)):
            with patch.object(freeze, "_program", return_value={}), \
                    patch.object(freeze_load, "exercise", return_value=dict(sample, **change)), \
                    self.subTest(change=change), self.assertRaises(lab.Failure):
                freeze.live(None, None, self.data, {}, self.tasks, self.tasks)


class InventoryTests(unittest.TestCase):
    def test_wrong_bytes_stop_before_go_and_hide_paths(self):
        with TemporaryDirectory() as folder:
            f = Path(folder) / "unreviewed"
            f.write_bytes(b"wrong")
            with patch.object(freeze_manifest.subprocess, "run") as cmd, \
                    redirect_stderr(StringIO()) as err, redirect_stdout(StringIO()) as out:
                self.assertEqual(freeze_manifest.main(["--candidate", str(f), "--gated", str(f),
                                                       "--platform", "linux/arm64"]), 1)
                cmd.assert_not_called()
                self.assertNotIn(str(f), err.getvalue())
                self.assertEqual(out.getvalue(), "")

    def test_go_settings_reject_tags_wrong_platform_or_duplicate_keys(self):
        settings = {"GOOS": "linux", "GOARCH": "arm64", "GOARM64": "v8.0", "CGO_ENABLED": "0",
                    "-buildmode": "exe", "-compiler": "gc", "-trimpath": "true"}
        module = "github.com/soulteary/owlmail"
        row = dict(Path=module + "/cmd/owlmail", Main=dict(Path=module, Version="(devel)"), GoVersion="go1.27.5")
        def inspect(values, role="candidate"):
            rows = [dict(Key=k, Value=v) for k, v in values]
            return freeze_manifest.metadata(dict(row, Settings=rows), "linux/arm64", role)
        self.assertEqual(inspect(settings.items())["settings"], settings)
        for key, value in (("-tags", "multiuser_rehearsal"), ("-race", "true"), ("GOOS", "darwin"),
                           ("CGO_ENABLED", "1"), ("vcs.modified", "true")):
            with self.subTest(key=key), self.assertRaises(lab.Failure):
                inspect({**settings, key: value}.items())
        with self.assertRaises(lab.Failure):
            inspect([*settings.items(), ("GOOS", "linux")])
        with self.assertRaises(lab.Failure):
            inspect(settings.items(), "gated")
        row["Main"]["Version"] = "changed"
        with self.assertRaises(lab.Failure):
            inspect(settings.items())
