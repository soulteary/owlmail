"""T17.2 offline checks. No network, browser or candidate is required here."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import api_check
import lab


class ApiCheckTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def test_doctor_must_report_expected_failure_and_exit_status(self):
        good = dict(name="multiuser_claim_policy", status="pass")
        bad = dict(name="multiuser_authority", status="fail")
        for checks, code, ready, allowed in (
            ([good, bad], 1, False, True),
            ([bad], 1, False, False),
            ([good, bad], 0, False, False),
            ([good, bad], 1, True, False),
            ([good, bad, dict(name="other", status="fail")], 1, False, False),
        ):
            result = SimpleNamespace(returncode=code, stdout=json.dumps(dict(checks=checks, ready=ready)))
            with self.subTest(code=code, ready=ready, checks=checks), \
                    patch.object(api_check.subprocess, "run", return_value=result):
                if allowed:
                    api_check._doctor("mock", self.root, "multiuser_authority")
                else:
                    with self.assertRaises(lab.Failure):
                        api_check._doctor("mock", self.root, "multiuser_authority")

    def test_doctor_must_not_write(self):
        def writing(*args, **kw):
            (self.root / "unexpected").write_bytes(b"changed")
            checks = [dict(name=key, status="pass") for key in ("multiuser_claim_policy", "multiuser_authority")]
            return SimpleNamespace(returncode=0, stdout=json.dumps(dict(checks=checks, ready=True)))

        with patch.object(api_check.subprocess, "run", side_effect=writing), self.assertRaises(lab.Failure):
            api_check._doctor("mock", self.root)

    def test_browser_needs_a_measured_delay_and_both_accounts(self):
        (self.root / "node_modules").mkdir()
        client = SimpleNamespace(web=12345)
        expected = dict(wait_ms=10120, cleared=True, recovered=True, switched=True)
        for n, change in enumerate(({}, {"wait_ms": 900}, {"wait_ms": 30000}, {"wait_ms": True},
                                    {"cleared": 1}, {"switched": False}, {"recovered": False}, {"extra": "private"})):
            result = SimpleNamespace(stdout=json.dumps(dict(expected, **change)))
            args = (client, self.root, self.root, self.root / str(n))
            with self.subTest(change=change), patch.object(api_check.subprocess, "run", return_value=result):
                if not change:
                    self.assertEqual(api_check._timeout(*args), expected)
                else:
                    with self.assertRaises(lab.Failure):
                        api_check._timeout(*args)

    def test_no_browser_for_invalid_local_port(self):
        with patch.object(api_check.subprocess, "run") as child:
            for n, port in enumerate((0, 65536, True, "12345")):
                with self.subTest(port=port), self.assertRaises(lab.Failure):
                    api_check._timeout(SimpleNamespace(web=port), self.root, self.root, self.root / str(n))
            child.assert_not_called()

    def test_failure_emits_no_partial_report_or_paths(self):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err, \
                patch.object(api_check, "exercise", side_effect=ValueError("private")):
            self.assertEqual(api_check.main(["--candidate", "private", "--gated", "private"]), 1)
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn("private", err.getvalue())
