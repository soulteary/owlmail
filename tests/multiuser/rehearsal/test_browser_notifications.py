"""Offline T16.2 checks for what the browser may receive and what leaves the lab."""
from base64 import b64encode
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import browser_notifications as browser
import lab
import notifications_mock as model


def archive(rows):
    payload = BytesIO()
    with ZipFile(payload, "w") as files:
        for key, data in rows:
            files.writestr(key + ".eml", data)
    return b64encode(payload.getvalue()).decode()


class BrowserObservation(unittest.TestCase):
    def setUp(self):
        self.client = SimpleNamespace(web=12345, password="never-send-this")
        self.raw = {}
        for user, address in model.ADDRESSES.items():
            letter = user[-1]
            for group in (letter, "AB"):
                key = "E-post-" + group
                self.raw["SIM-Copy-" + key + "-" + letter] = model._mime("SIM-Event-" + key, address)
            self.raw["SIM-Control-E-" + letter] = model._mime("SIM-Control-E")
        self.ids = {label: "private-id-" + str(n) for n, label in enumerate(self.raw)}
        self.messages = {value: self.raw[key] for key, value in self.ids.items()}
        self.people = browser._request(self.ids, browser.ADDRESSES, self.raw, "control")

    def observe(self, stage="control"):
        return browser.observe(self.client, self.ids, browser.ADDRESSES, self.raw, stage)

    def result(self, people):
        result = {}
        for user, rows in people.items():
            ids = sorted(row["id"] for row in rows)
            result[user] = dict(ids=ids, read=sorted(row["id"] for row in rows if row["read"]),
                                calendars=sorted(row["calendar"] for row in rows if row["calendar"]),
                                archive=archive((key, self.messages[key]) for key in ids) if rows else None)
        return result

    @patch.dict("os.environ", {"CHROME_BIN": "", "PLAYWRIGHT_BROWSERS_PATH": "", "OWLMAIL_MODE": "private"})
    def test_six_scoped_stages_without_browser(self):
        def fake(command, **kwargs):
            body = json.loads(kwargs["input"])
            self.assertEqual(set(body), {"port", "people"})
            self.assertEqual(command, ["node", browser.SCRIPT])
            self.assertNotIn("OWLMAIL_MODE", kwargs["env"])
            self.assertNotIn(self.client.password, kwargs["input"])
            return SimpleNamespace(stdout=json.dumps(self.result(body["people"])))

        expected = [(0, 0), (2, 2), (3, 3), (3, 3), (2, 3), (1, 3)]
        with patch.object(browser.subprocess, "run", side_effect=fake):
            for stage, sizes in zip(browser.STAGES, expected):
                report = self.observe(stage)
                self.assertEqual(report["visible"], dict(zip((model.A, model.B), sizes)))
                self.assertEqual(report["zip_entries"], report["visible"])
                self.assertEqual(report["read"], {model.A: int(stage == "read"), model.B: 0})
                self.assertIs(report["target_tested"], False)
                for text in ("@", "private-id", "Agenda ", "SIM-Event-", "archive"):
                    self.assertNotIn(text, json.dumps(report))

    def test_invalid_request_never_launches(self):
        with patch.object(browser.subprocess, "run") as launch:
            with self.assertRaises(lab.Failure):
                self.observe("other")
            self.raw["SIM-Control-E-A"] += b"x"
            with self.assertRaises(lab.Failure):
                self.observe()
            self.client.web = True
            with self.assertRaises(lab.Failure):
                self.observe("first_login")
            launch.assert_not_called()

    def test_other_mailbox_and_incomplete_views(self):
        for field in ("archive", "ids", "calendars", "read"):
            result = self.result(self.people)
            other = result[model.B]
            result[model.A][field] = other[field] if field != "read" else [other["ids"][0]]
            with self.subTest(field=field), self.assertRaises(lab.Failure):
                browser._verify("control", self.people, result)

    def test_zip_missing_or_different_bytes(self):
        for option in ("missing", "changed"):
            result = self.result(self.people)
            rows = [(key, self.messages[key]) for key in result[model.A]["ids"]]
            if option == "missing":
                rows.pop()
            else:
                rows[0] = rows[0][0], b"wrong"
            result[model.A]["archive"] = archive(rows)
            with self.subTest(option=option), self.assertRaises(lab.Failure):
                browser._verify("control", self.people, result)

    @patch.dict("os.environ", {"CHROME_BIN": "", "PLAYWRIGHT_BROWSERS_PATH": ""})
    def test_child_failure_stays_private(self):
        with patch.object(browser.subprocess, "run", side_effect=ValueError("private-id")):
            with self.assertRaisesRegex(lab.Failure, "^SIM-01 browser observation failed$"):
                self.observe()
