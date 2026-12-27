"""The combined CI path never requires a CLI, listener, Docker or deployment."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from email.message import EmailMessage
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import context19
import check
import lab
import loopback
import run
import signoff


class JointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = run.run()
        cls.reference = signoff.run()

    def test_offline_only_stable_and_redacted(self):
        with patch("socket.socket", side_effect=AssertionError("listener")), \
             patch("subprocess.Popen", side_effect=AssertionError("external process")):
            self.assertEqual(run.run(), self.model)
        self.assertNotIn("loopback", self.model)
        self.assertEqual(set(self.model["offline"]), {"T02.1", "T02.2", "T02.3", "T16.1", "T16.2", "T16.3", "T16.4", "T17.1", "T17.2", "T17.3", "T17.4", "T17.5"})
        self.assertEqual(self.model["public_gate"], "keep_closed")
        for key in ("target_tested", "release_approved", "pilot_approved"):
            self.assertIs(self.model[key], False)
        for text in ("@", "local-", "BEGIN:VCALENDAR", "Mock content", str(context19.REPO)):
            self.assertNotIn(text, json.dumps(self.model))

    def test_reject_inconsistent_handoff(self):
        for path, value in (
            (("T02.1", "verified_routes", "SIM-Route-B"), "SIM-A"),
            (("T16.1", "record", "delivery_id"), "SIM-Other"),
            (("T16.1", "trace", "receiver", "owner_ref"), "SIM-A"),
            (("T16.1", "projection_revision"), 1),
            (("T16.1", "writeback_only"), False),
            (("T17.1", "backup", "ics_sha256"), "0" * 64),
            (("T17.1", "delivery_records"), 2),
            (("T17.1", "timing_measured"), True),
        ):
            with self.subTest(path=path), self.assertRaises(lab.Failure):
                tasks = deepcopy(self.model["offline"])
                row = tasks
                for part in path[:-1]:
                    row = row[part]
                row[path[-1]] = value
                run.reconcile(self.reference, tasks["T02.1"], tasks["T16.1"], tasks["T17.1"])

    def test_no_partial_pair_or_deployment_inputs(self):
        for args in (["--candidate", "private"], ["--gated", "private"], ["--inventory", "private"],
                     ["--gated", "one", "--gated", "two"], ["--candidate", "", "--gated", "private"]):
            with self.subTest(args=args), patch.object(run, "run") as dispatch, redirect_stderr(StringIO()) as err:
                self.assertEqual(run.main(args), 2)
                dispatch.assert_not_called()
                self.assertNotIn("private", err.getvalue())

    def test_failed_check_is_redacted(self):
        with patch.object(run, "run", side_effect=ValueError("private")), \
             redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(run.main([]), 1)
            self.assertNotIn("private", err.getvalue())
            self.assertEqual(out.getvalue(), "")

    def test_only_known_pairs(self):
        manifest = check.read(check.HERE / "p02.v0.16.0.json")
        for target in ("linux/arm64", "darwin/arm64"):
            pair = loopback.hashes(target)
            self.assertIn(pair["candidate"], check.P04_LAB_HASHES)
            self.assertEqual(pair["gated"], manifest["builds"]["gated"]["binaries"][target]["sha256"])
            for digest in pair.values():
                self.assertFalse(check.valid("candidate_sha256", digest, False))
        with self.assertRaises(lab.Failure):
            loopback.hashes("linux/amd64")

    def test_neither_program_runs_before_both_match(self):
        with TemporaryDirectory() as tmp, patch.object(loopback.platform, "machine", return_value="arm64"), \
             patch.object(loopback.sys, "platform", "linux"), patch.object(loopback, "exercise") as exercise:
            source = Path(tmp) / "dummy"
            source.write_bytes(b"unrecognized")
            with self.assertRaises(lab.Failure):
                loopback.run(source, source, {}, {}, {})
            with patch.object(loopback, "digest", side_effect=[loopback.P04["linux/arm64"], "bad"]), \
                 self.assertRaises(lab.Failure):
                loopback.run(source, source, {}, {}, {})
            exercise.assert_not_called()
            self.assertEqual(source.read_bytes(), b"unrecognized")

    def test_isolated_copy_requires_its_original_body(self):
        copies = self.reference["ownership"]["copies"]
        label = "SIM-Past-A"
        msg = EmailMessage()
        msg["Subject"] = label
        msg.set_content(("Mock content for " + label).encode(), maintype="text", subtype="plain", cte="base64")
        loopback.content(label, msg, copies)
        msg.set_content("changed")
        with self.assertRaises(lab.Failure):
            loopback.content(label, msg, copies)


if __name__ == "__main__":
    unittest.main()
