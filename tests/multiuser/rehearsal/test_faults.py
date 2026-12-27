"""End-to-end evidence joins without an external SMTP service, target or operator."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from unittest.mock import Mock, patch
import unittest

import context19
import fault_inbox
import fault_transport
import faults
import lab
import run
import signoff


class FaultRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.tasks = run.run()["offline"]
        cls.result = cls.tasks["T16.3"]

    def test_complete_offline_matrix(self):
        r = self.result
        self.assertEqual(r["sources"]["business_sha256"], signoff._digest(self.tasks["T16.2"]))
        self.assertEqual(r["source"], "offline")
        self.assertIsNone(r["receiver"])
        self.assertEqual(r["public_gate"], "keep_closed")
        for flag in ("release_approved", "pilot_approved", "target_tested"):
            self.assertIs(r[flag], False)
        self.assertEqual(len(r["cases"]), 12)
        self.assertEqual(sum(len(row["timeline"]) for row in r["cases"].values()), 148)
        self.assertEqual(len(r["unresolved_control"]["timeline"]), 12)
        self.assertNotIn("SIM-F13", r["cases"])
        self.assertEqual(r["transport"]["SIM-F11"]["attempts"], 0)
        self.assertEqual(sum(len(row["reopens"]) for row in r["recovery"].values()), 32)
        self.assertTrue(all(row["archived"] and row["closed_store_verified"] for row in r["recovery"].values()))

    def test_wrong_series_or_first_receipt_stops_before_exercise(self):
        for change in (lambda t: t["T16.2"]["calendar"]["receipts"].pop(),
                       lambda t: t["T16.2"]["final"].clear(),
                       lambda t: t["T16.1"].update(attempts=2),
                       lambda t: t["T02.3"].update(pilot_approved=True)):
            tasks = deepcopy(self.tasks)
            change(tasks)
            with patch.object(faults, "_exercise") as exercise, self.assertRaises(lab.Failure):
                faults.offline(self.data, tasks)
            exercise.assert_not_called()

    def test_identical_totals_cannot_hide_a_late_or_duplicate_delivery(self):
        observed = deepcopy(self.result)
        checkpoints = []
        total = 0
        for case in faults.fault_review.MAIN:
            row = observed["transport"][case]
            row["mode"] = "loopback"
            for number in range(1, row["attempts"] + 1):
                new = int(number == row["attempts"] and row["copies"] == 1)
                total += new
                checkpoints.append(dict(case_id=case, attempt=number, new_copies=new, total=total))
        faults._check_attempts(observed, self.result, checkpoints)
        for change in (lambda rows: rows.reverse(),
                       lambda rows: rows[0].update(case_id="SIM-F13"),
                       lambda rows: rows[5].update(attempt=2),
                       lambda rows: rows[6].update(total=2),
                       lambda rows: rows[0].update(new_copies=False)):
            altered = deepcopy(checkpoints)
            change(altered)
            with self.assertRaises(lab.Failure):
                faults._check_attempts(observed, self.result, altered)

    def test_empty_inbox_cannot_supply_rejection_evidence(self):
        failed = self.result["transport"]["SIM-F08"]
        uncertain = self.result["transport"]["SIM-F13"]
        self.assertEqual(faults._evidence({"SIM-F13": uncertain}, {})["SIM-F13"]["receiver_evidence"], None)
        for key, row in (("SIM-F08", dict(failed, signals=uncertain["signals"])),
                         ("SIM-F13", dict(uncertain, receiver_evidence="rejected")),
                         ("SIM-F13", dict(uncertain, signals=failed["signals"]))):
            with self.assertRaises(lab.Failure):
                faults._evidence({key: row}, {})

    def test_raw_message_must_identify_the_original_attempt(self):
        case = "SIM-F07"
        key = case + "-Delivery"
        body, calendar = fault_transport._payload(case)
        wire = fault_transport.message(case, body, calendar)
        actual = fault_inbox.decode(key, wire)
        self.assertEqual(actual["ics_sha256"], self.result["transport"][case]["ics_sha256"])
        for bad in (wire.replace(b"SIM-F07-Delivery", b"SIM-F06-Delivery"),
                    wire.replace(b"SIM-F07-Event.ics", b"SIM-F08-Event.ics"),
                    wire.replace(b"text/calendar", b"text/plain")):
            with self.assertRaises(lab.Failure):
                fault_inbox.decode(key, bad)

    def test_unplanned_signal_never_sends(self):
        with patch.object(fault_transport.delivery, "_session") as session:
            for signal, raw in (("unexpected", None), ("data_250", None),
                                ("data_250_unknown", b"wire"), ("connection_unavailable", b"wire")):
                with self.assertRaises(lab.Failure):
                    fault_transport._local(object(), signal, raw)
            session.assert_not_called()

    def test_restart_does_not_accept_substitute_ids(self):
        receiver, client = fault_inbox.Receiver(), Mock()
        receiver.ids = {"SIM-F06-Delivery": "original"}
        client.mailbox.side_effect = [{}, {"SIM-F06-Copy": {"id": "different", "read": False}}]
        with self.assertRaises(lab.Failure):
            receiver.observe(client, {"SIM-F06-Delivery": b"wire"})
        client.http.assert_not_called()

    def test_failed_reconciliation_has_no_partial_report(self):
        with patch.object(faults.fault_review, "review", side_effect=ValueError("private")), \
             redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(run.main([]), 1)
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn("private", err.getvalue())
