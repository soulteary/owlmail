"""T16.3. Fixed SIM-01 sender boundaries, with optional delivery to the private P04 lab."""
from email.message import EmailMessage
from email.policy import SMTP
from hashlib import sha256
import socket
import ssl

import context19
import delivery
import delivery_mock
import lab
from lab import require


SENDER, RECIPIENT = "a2" + lab.DOMAIN, "a" + lab.DOMAIN
CONTROL = "SIM-F13"
# One entry per *permitted* attempt. Faults after DATA affect only the model's
# observation. Neither the candidate nor the system's network settings change.
_PLAN = {
    "SIM-F01": ("domain_rejected",),
    "SIM-F02": ("untrusted_certificate", "untrusted_certificate"),
    "SIM-F03": ("connection_unavailable", "connection_unavailable"),
    "SIM-F04": ("simulated_temporary_rejection", "data_250"),
    "SIM-F05": ("data_250",),
    "SIM-F06": ("data_250_then_simulated_worker_stop",),
    "SIM-F07": ("data_250_then_simulated_reply_loss",),
    "SIM-F08": ("simulated_receiver_rejection_then_reply_loss",),
    "SIM-F09": ("data_250_then_simulated_quit_failure",),
    "SIM-F10": ("data_250",),
    "SIM-F11": (),
    "SIM-F12": ("data_250",),
    CONTROL: ("simulated_reply_loss_without_receipt",),
}


def _payload(case_id):
    event = (case_id + "-Event").encode("ascii")
    return event, delivery_mock.ICS.replace(b"SIM-Event-01", event)


def message(case_id, body, ics):
    """Generate the same per-delivery MIME bytes offline and in either loopback lab."""
    require(case_id in _PLAN and (body, ics) == _payload(case_id), "Unexpected fault payload")
    msg = EmailMessage(policy=SMTP)
    msg["From"], msg["To"] = SENDER, RECIPIENT
    msg["Subject"], msg[delivery.HEADER] = case_id + "-Copy", case_id + "-Delivery"
    msg.set_content(body, maintype="text", subtype="plain", cte="base64", params={"charset": "utf-8"})
    msg.add_attachment(ics, maintype="text", subtype="calendar", cte="base64", filename=case_id + "-Event.ics")
    msg.set_boundary(case_id + "-mixed")
    return msg.as_bytes()


def _untrusted(client):
    # The temporary self-signed certificate cannot chain to an empty trust
    # store. Never authenticate and never change the real client's TLS policy.
    require(lab.HOST == "127.0.0.1" and type(client.smtps) is int and 0 < client.smtps < 65536,
            "Unexpected test listener")
    isolated = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with socket.create_connection((lab.HOST, client.smtps), timeout=8) as conn:
        try:
            with isolated.wrap_socket(conn, server_hostname=lab.HOST):
                raise lab.Failure("Expected certificate rejection")
        except ssl.SSLCertVerificationError:
            return


def _unavailable():
    # Reserve a local TCP port without listening. No stopped real service,
    # address discovery, host lookup or alternate mail target is necessary.
    require(lab.HOST == "127.0.0.1", "Expected private loopback")
    with socket.socket() as reserved, socket.socket() as probe:
        reserved.bind((lab.HOST, 0))
        probe.settimeout(3)
        try:
            probe.connect(reserved.getsockname())
        except ConnectionRefusedError:
            return "connect_refused"
        except socket.timeout:
            # Only this reserved, non-listening socket can use this outcome.
            # No SMTP request has been made. A DATA timeout remains ambiguous.
            return "connect_timeout"
        raise lab.Failure("Expected a non-listening socket")


def _local(client, signal, wire):
    require((signal in {"data_250", "data_250_then_simulated_worker_stop", "data_250_then_simulated_reply_loss",
                        "data_250_then_simulated_quit_failure"} and wire is not None)
            or (signal in {"untrusted_certificate", "connection_unavailable", "domain_rejected",
                           "simulated_temporary_rejection", "simulated_receiver_rejection_then_reply_loss"}
                and wire is None), "Unexpected transport boundary")
    if signal == "untrusted_certificate":
        _untrusted(client)
    elif signal == "connection_unavailable":
        return _unavailable()
    elif signal == "domain_rejected" or wire is not None:
        with delivery._session(client) as smtp:
            require(smtp.mail(SENDER)[0] == 250, "Fault sender rejected")
            if signal == "domain_rejected":
                require(smtp.rcpt("a@other.test")[0] == 550, "Expected permanent domain rejection")
            else:
                require(smtp.rcpt(RECIPIENT)[0] == 250 and smtp.data(wire)[0] == 250,
                        "Unconfirmed fault notification")


class Transport:
    """A single main matrix or an independent, offline F13 control per instance."""
    def __init__(self, client=None):
        self.client = client
        self.connect_results = []
        self.receipts = {}  # Private wire bytes, compared with API and stopped storage by the caller.
        self._signals = {}
        self._failed = False

    def submit(self, case_id, attempt, delivery_id, body, ics):
        require(not self._failed and case_id in _PLAN and delivery_id == case_id + "-Delivery"
                and type(body) is bytes and type(ics) is bytes and (body, ics) == _payload(case_id),
                "Wrong SIM-01 delivery identity or payload")
        control = case_id == CONTROL
        require((not control or self.client is None)
                and (not self._signals or control == (CONTROL in self._signals)), "Keep F13 separate")
        history = self._signals.get(case_id, [])
        require(type(attempt) is int and attempt == len(history) + 1 <= len(_PLAN[case_id])
                and delivery_id not in self.receipts, "Unauthorized or duplicate SIM-01 attempt")
        signal = _PLAN[case_id][attempt - 1]
        wire = message(case_id, body, ics) if signal.startswith("data_250") else None
        # A surprise interruption may have occurred after acceptance. Refuse
        # further submissions even when the caller catches that exception.
        self._failed = True
        if self.client is not None:
            outcome = _local(self.client, signal, wire)
            if signal == "connection_unavailable":
                require(outcome in ("connect_refused", "connect_timeout"), "Expected pre-SMTP failure")
                self.connect_results.append(outcome)
        if wire is not None:
            self.receipts[delivery_id] = wire
        self._signals[case_id] = history + [signal]
        self._failed = False

    def observations(self):
        """No public raw mail, delivery address, generated ID, secret or temporary path."""
        cases = [CONTROL] if CONTROL in self._signals else [key for key in _PLAN if key != CONTROL]
        require(not self._failed and all(tuple(self._signals.get(k, [])) == _PLAN[k] for k in cases),
                "Incomplete SIM-01 transport")
        result = {}
        for key in cases:
            delivery_id = key + "-Delivery"
            signals = self._signals.get(key, [])
            stored = any(signal.startswith("data_250") for signal in signals)
            body, ics = _payload(key)
            if stored:
                require(self.receipts.get(delivery_id) == message(key, body, ics), "Changed SIM-01 receipt")
            rejected = "simulated_receiver_rejection_then_reply_loss" in signals
            result[key] = dict(delivery_id=delivery_id, attempts=len(signals), copies=int(stored),
                               receiver_evidence="stored" if stored else "rejected" if rejected else None,
                               copy_ids=[key + "-Copy"] if stored else [],
                               body_sha256=sha256(body).hexdigest() if stored else None,
                               ics_sha256=sha256(ics).hexdigest() if stored else None,
                               signals=list(signals), mode="offline" if self.client is None else "loopback")
        require(len(self.receipts) == sum(r["copies"] for r in result.values()), "Extra SIM-01 receipt")
        return result
