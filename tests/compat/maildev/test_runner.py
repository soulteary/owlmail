"""Offline checks for the release comparison and its failure modes."""
import contextlib
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import run


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.expected = json.loads(run.EXPECTED.read_text())
        self.actual = deepcopy(self.expected)

    def verified(self):
        with contextlib.redirect_stdout(StringIO()):
            return run.verify(self.actual, self.expected)

    def test_difference_requires_the_exact_observations(self):
        self.assertTrue(self.verified())
        row = self.actual["routes"][run.DELETE]
        row["OwlMail"]["pending"]["status"] = 200
        self.assertFalse(self.verified())
        self.assertEqual(row["status"], "new_difference")

    def test_equal_changes_to_both_services_also_fail(self):
        row = self.actual["routes"][run.HEALTH]
        row["both"]["get"]["body"] = 1  # true and 1 compare equal in Python
        self.assertFalse(self.verified())
        self.assertEqual(row["status"], "new_difference")
        self.assertFalse(run.equal([1, 2], [2, 1]))

    def test_missing_positive_control_fails(self):
        rule = self.actual["rules"]["allow_then_deny"]
        rule["MailDev"] = []
        self.assertFalse(self.verified())
        self.assertEqual(rule["status"], "new_difference")

    def test_missing_or_changed_relay_controls_fail(self):
        for key in ("retry", run.RELAY, run.OVERRIDE):
            self.actual = deepcopy(self.expected)
            del self.actual["facade_controls"][key]
            self.assertFalse(self.verified())
        self.actual = deepcopy(self.expected)
        self.actual["facade_controls"][run.RELAY]["delete_http"][1] = 200
        self.assertFalse(self.verified())
        del self.actual["facade_controls"]
        self.assertFalse(self.verified())

    def test_job_link_must_identify_the_same_job(self):
        headers = {"Location": "/api/v1/relay-jobs/x", "X-OwlMail-Relay-Job-ID": "x"}
        self.assertEqual(run.check_job_link(headers), headers["Location"])
        for value in ("", "y", None):
            headers["X-OwlMail-Relay-Job-ID"] = value
            with self.assertRaises(AssertionError):
                run.check_job_link(headers)

    def test_owlmail_version_and_source_are_both_checked(self):
        info = {"version": run.PINS["OwlMail"]["version"], "commit": run.source_id()}
        server = SimpleNamespace(product="OwlMail", request=lambda *args: (200, None, info))
        run.version(server)
        for key in ("version", "commit"):
            good = info[key]
            info[key] = "unknown"
            with self.assertRaises(AssertionError):
                run.version(server)
            info[key] = good

    def test_local_source_excludes_the_comparison_itself(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            inputs = ["go.mod", "go.sum", "VERSION", "cmd/owlmail/main.go", "internal/api/api.go",
                      "web/assets.go", "web/app.js", "openapi/embed.go", "openapi/openapi.yaml",
                      "openapi/openapi.json", "openapi/multiuser.json", "openapi/multiuser.yaml"]
            for name in inputs:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(b"a")
            baseline = run.source_id(root)
            for name in ("tests/compat/maildev/expected.json", "docs/comparison-baselines.json",
                         "internal/api/api_test.go"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(b"b")
            self.assertEqual(run.source_id(root), baseline)
            for name in inputs:
                (root / name).write_bytes(b"c")
                self.assertNotEqual(run.source_id(root), baseline, name)
                (root / name).write_bytes(b"a")

    def test_partial_run_keeps_completed_routes_only(self):
        rows = {name: {key: {} for key in run.ROUTES} for name in ("MailDev", "OwlMail")}
        for name in rows:
            rows[name][run.HEALTH] = self.expected["routes"][run.HEALTH]["both"]
            rows[name][run.RELAY] = {"accepted": self.expected["routes"][run.RELAY][name]["accepted"]}
        self.actual = run.snapshot(rows, {name: {} for name in rows}, {}, {}, self.expected, True)
        self.assertFalse(self.verified())
        self.assertEqual(self.actual["routes"][run.HEALTH]["status"], "match")
        for route in set(run.ROUTES) - {run.HEALTH}:
            self.assertEqual(self.actual["routes"][route]["status"], "not_run")
        for rule in self.actual["rules"].values():
            self.assertEqual(rule["status"], "not_run")

    def test_transient_data_only(self):
        server = SimpleNamespace(folder="/tmp/mailbox")
        data = {"path": "/tmp/mailbox/mail/abc123.eml", "remote": "127.0.0.1:54321",
                "parts": [True, 1, None, "你好"]}
        self.assertEqual(run.normalized(data, server, {"abc123": "sample"}), {
            "path": "<instance>/mail/<sample>.eml", "remote": "127.0.0.1:<port>",
            "parts": [True, 1, None, "你好"],
        })
