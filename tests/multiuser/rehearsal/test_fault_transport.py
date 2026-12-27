"""T16.3 transport checks for public CI. No listeners or external connections."""
from email.parser import BytesParser
from email.policy import default
from hashlib import sha256
import json
import ssl
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import context19
import delivery
import delivery_mock
import fault_transport as transport
import faults_mock
import lab


def submit(tx, number, attempt=1):
    ref = f"SIM-F{number:02}"
    body = (ref + "-Event").encode()
    tx.submit(ref, attempt, ref + "-Delivery", body, delivery_mock.ICS.replace(b"SIM-Event-01", body))


def exercise(tx):
    for number, attempts in enumerate((1, 2, 2, 2, 1, 1, 1, 1, 1, 1, 0, 1), 1):
        for attempt in range(1, attempts + 1):
            submit(tx, number, attempt)
    return tx.observations()


class FaultTransportTests(unittest.TestCase):
    def test_offline_receipts_match_archived_faults(self):
        with patch("socket.socket", side_effect=AssertionError("listener")), \
             patch.object(delivery, "_session", side_effect=AssertionError("SMTP")):
            tx = transport.Transport()
            rows = exercise(tx)
            control = transport.Transport()
            submit(control, 13)
            missing = control.observations()
        model = faults_mock.run(context19.load())
        self.assertEqual((len(rows), len(tx.receipts), sum(r["attempts"] for r in rows.values())), (12, 7, 14))
        self.assertEqual(set(missing), {"SIM-F13"})
        for case in [*model["cases"].values(), model["unresolved_control"]]:
            row = {**rows, **missing}[case["case_id"]]
            for field in ("delivery_id", "attempts", "copies", "copy_ids", "receiver_evidence"):
                self.assertEqual(row[field], case[field])
        self.assertEqual(rows["SIM-F08"]["receiver_evidence"], "rejected")
        self.assertIsNone(missing["SIM-F13"]["receiver_evidence"])
        for token in ("@", "BEGIN:VCALENDAR", "local-b", "From:", "localhost", str(context19.REPO)):
            self.assertNotIn(token, json.dumps([rows, missing]))

    def test_eml_headers_and_decoded_attachments(self):
        tx = transport.Transport()
        rows = exercise(tx)
        for number in (4, 5, 6, 7, 9, 10, 12):
            ref = f"SIM-F{number:02}"
            row = rows[ref]
            wire = tx.receipts[row["delivery_id"]]
            msg = BytesParser(policy=default).parsebytes(wire)
            self.assertEqual(msg.get_all(delivery.HEADER), [row["delivery_id"]])
            self.assertEqual(msg["Subject"], ref + "-Copy")
            self.assertEqual((msg["From"], msg["To"]), ("a2@example.test", "a@example.test"))
            body, calendar = list(msg.iter_parts())
            self.assertEqual((body.get_content_type(), calendar.get_content_type()), ("text/plain", "text/calendar"))
            self.assertEqual(calendar.get_filename(), ref + "-Event.ics")
            for part, key in ((body, "body_sha256"), (calendar, "ics_sha256")):
                self.assertEqual(sha256(part.get_payload(decode=True)).hexdigest(), row[key])

    def test_loopback_contract_uses_one_target(self):
        tx = transport.Transport(object())
        with patch.object(delivery, "_session") as session, patch.object(transport, "_untrusted") as tls, \
             patch.object(transport, "_unavailable") as unavailable:
            unavailable.return_value = "connect_refused"
            smtp = session.return_value.__enter__.return_value
            smtp.mail.return_value = smtp.data.return_value = (250, b"ok")
            smtp.rcpt.side_effect = lambda addr: (550 if addr == "a@other.test" else 250, b"response")
            rows = exercise(tx)
        self.assertEqual((tls.call_count, unavailable.call_count), (2, 2))
        self.assertEqual((session.call_count, smtp.mail.call_count, smtp.data.call_count), (8, 8, 7))
        self.assertEqual([c.args[0] for c in smtp.rcpt.call_args_list], ["a@other.test"] + ["a@example.test"] * 7)
        self.assertEqual([c.args[0] for c in smtp.data.call_args_list], list(tx.receipts.values()))
        self.assertTrue(all(row["mode"] == "loopback" for row in rows.values()))

    def test_reject_wrong_case_attempt_or_payload_before_smtp(self):
        tx = transport.Transport(object())
        with patch.object(delivery, "_session") as session:
            for case, attempt in ((11, 1), (13, 1), (1, 2), (4, 2), (7, True), (14, 1)):
                with self.subTest(case=case), self.assertRaises(lab.Failure):
                    submit(tx, case, attempt)
            with self.assertRaises(lab.Failure):
                tx.submit("SIM-F06", 1, "SIM-F07-Delivery", *transport._payload("SIM-F06"))
            with self.assertRaises(lab.Failure):
                tx.submit("SIM-F06", 1, "SIM-F06-Delivery", *transport._payload("SIM-F07"))
            session.assert_not_called()

    def test_control_isolation_and_no_retry_of_unknown_or_accepted(self):
        for prior, forbidden in ((13, 8), (7, 13), (7, 7), (9, 9)):
            tx = transport.Transport()
            submit(tx, prior)
            with self.subTest(prior=prior, forbidden=forbidden), self.assertRaises(lab.Failure):
                submit(tx, forbidden, 2 if prior == forbidden else 1)
        with self.assertRaises(lab.Failure):
            tx.observations()

    def test_unexpected_data_failure_is_not_retried(self):
        tx = transport.Transport(object())
        with patch.object(delivery, "_session") as session:
            smtp = session.return_value.__enter__.return_value
            smtp.mail.return_value = smtp.rcpt.return_value = (250, b"ok")
            smtp.data.side_effect = ConnectionResetError()
            with self.assertRaises(ConnectionResetError):
                submit(tx, 7)
            with self.assertRaises(lab.Failure):
                submit(tx, 7)
            with self.assertRaises(lab.Failure):
                tx.observations()
            smtp.data.assert_called_once()
            self.assertFalse(tx.receipts)

    def test_expected_tls_failure_is_specific(self):
        client = SimpleNamespace(smtps=1465)
        with patch("socket.create_connection"), patch("ssl.SSLContext") as context:
            wrap = context.return_value.wrap_socket
            wrap.side_effect = ssl.SSLCertVerificationError()
            transport._untrusted(client)
            wrap.side_effect = ConnectionResetError()
            with self.assertRaises(ConnectionResetError):
                transport._untrusted(client)
            wrap.side_effect = None
            with self.assertRaises(lab.Failure):
                transport._untrusted(client)

    def test_unavailable_before_smtp(self):
        for error in (ConnectionRefusedError(), socket.timeout(), ConnectionResetError(), None):
            reserved, probe = MagicMock(), MagicMock()
            reserved.__enter__.return_value.getsockname.return_value = (lab.HOST, 1465)
            connect = probe.__enter__.return_value.connect
            connect.side_effect = error
            with patch("socket.socket", side_effect=(reserved, probe)):
                if isinstance(error, ConnectionRefusedError):
                    self.assertEqual(transport._unavailable(), "connect_refused")
                elif isinstance(error, socket.timeout):
                    self.assertEqual(transport._unavailable(), "connect_timeout")
                else:
                    with self.assertRaises(ConnectionResetError if error else lab.Failure):
                        transport._unavailable()
                connect.assert_called_once_with((lab.HOST, 1465))

    def test_bad_or_extra_receipt_rejected(self):
        for key in ("SIM-F06-Delivery", "SIM-F08-Delivery"):
            tx = transport.Transport()
            exercise(tx)
            tx.receipts[key] = b"wrong"
            with self.assertRaises(lab.Failure):
                tx.observations()
