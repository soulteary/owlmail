"""T16.2 checks. The fixture and all role, address and message IDs are fictional."""
from base64 import b64encode
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import check
import notifications_mock as model
from history_mock import A, B, NEW, ORIGINAL, OTHER
from scope_mock import PRIMARY, COMPARISON


class NotificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.read(check.HERE / "mock.json")
        cls.report = model.run(cls.data)
        cls.routes = {NEW: A, ORIGINAL: B}

    def test_fixed_inventory_and_current_contacts_only(self):
        self.assertEqual(model.run(self.data), json.loads(json.dumps(self.report)))
        self.assertEqual(self.report["verified_routes"], self.routes)
        self.assertFalse(self.report["live_delivery"] or self.report["release_approved"] or self.report["target_tested"])
        with patch.object(model.signoff, "run") as review, self.assertRaises(ValueError):
            model.run(check.read(check.HERE / "target.example.json"))
        review.assert_not_called()
        bad = model.signoff.run()
        bad["ownership"]["routes"][OTHER]["state"] = "bound"
        with patch.object(model.signoff, "run", return_value=bad), self.assertRaises(ValueError):
            model.run(self.data)

    def test_event_acl_receipts_and_calendar_counts(self):
        self.assertEqual(self.report["totals"], dict(events=12, notifications=16, ics=16,
                                                     control_messages=2, control_copies=4))
        for result in self.report["policies"].values():
            receipts = result["receipts"]
            self.assertEqual([len(result["events"]), len(receipts)], [6, 8])
            for event in result["events"]:
                expected = {"A": [A], "B": [B], "AB": [A, B]}[event["group"]]
                copies = [r for r in receipts if r["event_id"] == event["event_id"]]
                self.assertEqual(event["audience"], expected)
                self.assertEqual([r["subject"] for r in copies], expected)
                self.assertEqual([r["delivery_id"] for r in copies], event["delivery_ids"])
                for r in copies:
                    self.assertEqual(self.routes[r["recipient"]], r["subject"])
                    self.assertEqual((r["state"], r["revision"], r["attempt"]), ("accepted", 2, 1))
                    self.assertEqual(r["ics_filename"], event["event_id"] + ".ics")
                    self.assertEqual(len(r["ics_sha256"]), 64)
                    self.assertEqual(len(r["copy_sha256"]), 64)
            a, b = result["control"]["copies"]
            self.assertNotEqual(a["copy_id"], b["copy_id"])
            self.assertEqual(a["copy_sha256"], b["copy_sha256"])
            self.assertTrue(a["deleted"] and not b["deleted"])

    def test_reopened_manifests_match_exact_remaining_copies(self):
        for policy, n in ((PRIMARY, 0), (COMPARISON, 2)):
            report = self.report["policies"][policy]
            self.assertTrue(report["reopened"])
            self.assertEqual(report["retained"], 4 if policy == PRIMARY else 0)
            self.assertEqual(report["stages"], dict(first_login={A: n, B: n}, post_login={A: n + 2, B: n + 2},
                                                   with_control={A: n + 3, B: n + 3}, read={A: 1, B: 0},
                                                   final={A: n + 1, B: n + 3}))
            self.assertEqual(report["zip_entries"], report["stages"]["with_control"])
            entries = report["receipts"] + report["control"]["copies"]
            self.assertEqual(set(report["manifest"]), {r["copy_id"] for r in entries if not r["deleted"]})
            self.assertEqual(len(report["manifest"]), 8)
            for r in entries:
                if r["deleted"]:
                    self.assertEqual((r["subject"], r.get("group")), (A, "AB" if "event_id" in r else None))
                    continue
                item = report["manifest"][r["copy_id"]]
                self.assertFalse(item["read"])
                self.assertEqual(item["copy_sha256"], r["copy_sha256"])
                self.assertEqual(item["ics_sha256"], r.get("ics_sha256"))
                self.assertEqual(item["owner"], None if not n and r.get("phase") == "pre" else r["subject"])

    def _pending(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript(model.SCHEMA)
        model._publish(db, "V", "pre", self.routes)
        return db

    def test_new_store_requires_its_own_complete_windows(self):
        db = self._pending()
        for change in ({"ref": "SIM-Proof-A"}, {"subject": B}, {"start": 2}, {"end": 4}):
            proofs = {p["address"]: p for p in deepcopy(self.report["policies"][COMPARISON]["continuity"])}
            proofs[NEW].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                model._login(db, COMPARISON, self.routes, proofs)
            self.assertEqual(model._counts(db), {A: 0, B: 0})

    def test_mime_recipient_html_filename_and_attachment_drift(self):
        label = "SIM-Fixture"
        raw = model._mime(label, NEW)
        start = b64encode(model._calendar(label))[:16]
        for marker in (NEW.encode(), b"<p>Agenda", b"SIM-Fixture.ics", start):
            self.assertIn(marker, raw)
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                model._inspect(raw.replace(marker, b"X" * len(marker), 1), label, NEW)

    def test_foreign_cursor_batch_and_run_cleanup(self):
        db = self._pending()
        control = model._control(db, "E", self.routes)
        keys = [record["copy_id"] for record in control["copies"]]
        before = model._manifest(db)
        for op in ("delete", "read", "export"):
            self.assertEqual(model._personal(db, A, keys, op), (404, "missing"))
        self.assertEqual(model._manifest(db), before)
        self.assertEqual(model._wait(db, A, (B, 4), control["run_id"], NEW), (400, []))
        self.assertEqual(model._wait(db, A, (A, 4), control["run_id"], ORIGINAL), (200, []))
        self.assertEqual(model._wait(db, A, (A, 4), control["run_id"], NEW), (200, keys[:1]))

    def test_accepted_ledger_without_a_copy_and_bad_export_fail(self):
        publish = model._publish

        def lose_copy(db, prefix, phase, routes):
            result = publish(db, prefix, phase, routes)
            db.execute("DELETE FROM inbox WHERE id=?", (result[1][0]["copy_id"],))
            return result

        with TemporaryDirectory() as root:
            with patch.object(model, "_publish", lose_copy), self.assertRaises(ValueError):
                model._policy(Path(root) / "partial.sqlite", PRIMARY, self.routes)
            with patch.object(model.ZipFile, "read", return_value=b"changed"), self.assertRaises(ValueError):
                model._policy(Path(root) / "damaged.sqlite", PRIMARY, self.routes)


if __name__ == "__main__":
    unittest.main()
