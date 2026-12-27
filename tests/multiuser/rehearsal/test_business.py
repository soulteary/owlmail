"""Check notification joins and local storage invariants without starting a service."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import context19
import business
from history_mock import A, B
import lab
import notification_store as store
import notifications_mock as model
import run


class BusinessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = context19.load()
        cls.ref = store.reference(data)
        cls.result = run.run()["offline"]["T16.2"]

    def test_fresh_policy_and_final_ownership(self):
        result = self.result
        self.assertEqual(result["policy"], "explicit-history")
        self.assertIsNone(result["browser"])
        self.assertIs(result["local_process"], False)
        self.assertEqual(result["public_gate"], "keep_closed")
        for flag in ("pilot_approved", "target_tested", "release_approved"):
            self.assertIs(result[flag], False)
        self.assertEqual(result["stages"], self.ref["stages"])
        self.assertEqual([result["checkpoints"][k]["copies"] for k in store.STAGES], [4, 4, 8, 10, 10, 9, 8])
        self.assertEqual(result["checkpoints"]["read"]["read"], {A: 1, B: 0})
        self.assertEqual(result["checkpoints"]["deleted"]["visible"], {A: 2, B: 3})
        self.assertEqual(result["checkpoints"]["final"]["visible"], {A: 1, B: 3})
        self.assertEqual(result["checkpoints"]["final"]["isolated"], 4)
        self.assertEqual(result["checkpoints"]["final"]["calendars"], 7)
        self.assertNotIn(store.SHARED, result["final"])
        self.assertNotIn(store.CONTROL, result["final"])
        for label in ("SIM-Copy-E-post-AB-B", "SIM-Control-E-B"):
            self.assertEqual(result["final"][label]["owner"], B)
            self.assertIs(result["final"][label]["read"], False)

    def test_inconsistent_projection_rejected_for_every_copy(self):
        for i in range(10):
            calendar = deepcopy(self.result["calendar"])
            item = (calendar["receipts"] + calendar["control"]["copies"])[i]
            item["route"] = "SIM-Route-B"
            with self.subTest(i=i), self.assertRaises(lab.Failure):
                business._links(self.ref, calendar)

    def test_missing_or_changed_writeback_rejected(self):
        for name, value in (("receipt_id", "other"), ("copy_id", "other"), ("projection_revision", 1),
                            ("projection_pending", True), ("lease_valid", False)):
            calendar = deepcopy(self.result["calendar"])
            trace = calendar["traces"][calendar["receipts"][0]["delivery_id"]]
            trace[name] = value
            with self.subTest(field=name), self.assertRaises(lab.Failure):
                business._links(self.ref, calendar)

    def test_wrong_read_count_or_hidden_copy_rejected(self):
        for change in (lambda x: x["stages"]["read"].update({"SIM-B": 1}),
                       lambda x: x["manifest"].pop("SIM-Copy-E-pre-A-A"),
                       lambda x: x["manifest"]["SIM-Copy-E-pre-A-A"].update(owner=A)):
            ref = deepcopy(self.ref)
            change(ref)
            with self.assertRaises(lab.Failure):
                business._summary(ref)

    def test_calendar_for_isolated_mail_requires_the_stored_bytes(self):
        row = self.ref["receipts"][0]
        content = model._calendar(row["event_id"])
        item = dict(generatedFileName="sample.ics", storage="local", size=len(content),
                    contentSha256=row["ics_sha256"])
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "copy"
            folder.mkdir()
            path = folder / "sample.ics"
            path.write_bytes(content)
            args = Path(tmp), "copy", dict(attachments=[item]), row
            self.assertEqual(store._calendar(*args), row["ics_sha256"])
            path.write_bytes(content[:-1] + b"x")
            with self.assertRaises(lab.Failure):
                store._calendar(*args)

    def test_observation_order(self):
        with self.assertRaises(lab.Failure), patch.object(store, "_boxes") as lookup:
            store.Store(self.ref).scan(None, "first_login", {})
        lookup.assert_not_called()

    def test_explicit_browser_opt_in_requires_pair(self):
        for args in (["--browser"], ["--candidate", "one", "--browser"],
                     ["--candidate", "one", "--gated", "--browser"]):
            with patch.object(run, "run") as main, redirect_stderr(StringIO()):
                self.assertEqual(run.main(args), 2)
                main.assert_not_called()
        with patch.object(run, "run", return_value={}) as main, redirect_stdout(StringIO()):
            self.assertEqual(run.main(["--candidate", "one", "--gated", "two", "--browser"]), 0)
            main.assert_called_once_with(candidate=Path("one"), gated=Path("two"), browser=True)

    def test_failed_business_check_has_no_partial_output(self):
        with patch.object(business, "offline", side_effect=lab.Failure("private")), \
             redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(run.main([]), 1)
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn("private", err.getvalue())
