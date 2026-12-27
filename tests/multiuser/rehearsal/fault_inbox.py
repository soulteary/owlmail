"""Observe delivery IDs independently in the two personal views and stopped mail store."""
from contextlib import closing
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
import sqlite3
from urllib.parse import quote

import context19
import check
import delivery
import delivery_mock
import fault_transport
from lab import require
from personal_notifications import USERS
import reassignment


def _digest(content):
    return sha256(content).hexdigest()


def decode(key, wire):
    """Distinguish a receipt for this exact immutable event from a count or subject match."""
    case = key.removesuffix("-Delivery")
    label = case + "-Copy"
    event = case + "-Event"
    msg = BytesParser(policy=policy.default).parsebytes(wire)
    headers = {"From": fault_transport.SENDER, "To": fault_transport.RECIPIENT,
               "Subject": label, delivery.HEADER: key}
    require(key == case + "-Delivery" and all(msg.get_all(k) == [v] for k, v in headers.items())
            and not any(p.defects for p in msg.walk()) and msg.get_content_type() == "multipart/mixed",
            "Fault message header mismatch")
    parts = list(msg.iter_parts())
    require(len(parts) == 2 and parts[0].get_content_type() == "text/plain"
            and parts[1].get_content_type() == "text/calendar" and parts[1].is_attachment()
            and parts[1].get_filename() == event + ".ics", "Unexpected fault message structure")
    body, ics = (p.get_payload(decode=True) for p in parts)
    require(body == event.encode() and ics == delivery_mock.ICS.replace(b"SIM-Event-01", body),
            "Different event at receiver")
    return dict(copy_id=label, body_sha256=_digest(body), ics_sha256=_digest(ics))


def _binding(root):
    """The fault lab binds before any delivery, so neither route has pending history."""
    path = root / "control/control.sqlite"
    require(not (root / "listeners.json").exists()
            and not any(path.with_name(path.name + ext).exists() for ext in ("-wal", "-shm", "-journal")),
            "Fault store is not stopped")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        rows = db.execute("""
            SELECT i.subject,r.address,m.id
              FROM recipient_route r JOIN mailbox m ON r.mailbox_id=m.id
              JOIN identity i ON i.id=m.owner_identity_id AND i.personal_mailbox_id=m.id
              JOIN binding_audit a ON a.route_id=r.id AND a.identity_id=i.id
             WHERE i.namespace=r.namespace AND r.namespace='main' AND r.state='bound'
               AND m.state='personal' AND m.retired_at IS NULL AND m.merged_into_id IS NULL
               AND a.source_id=a.target_id AND a.target_id=m.id AND a.evidence='trusted_login'
               AND a.revision=r.revision AND r.revision=1
        """).fetchall()
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                and not db.execute("PRAGMA foreign_key_check").fetchall()
                and all(db.execute("SELECT count(*) FROM " + table).fetchone() == (2,)
                        for table in ("identity", "mailbox", "recipient_route", "binding_audit")),
                "Unexpected fault store bindings")
    require(len(rows) == len({r[2] for r in rows}) == 2
            and {(user, addr) for user, addr, _ in rows} ==
            {("local-a", "a2@example.test"), ("local-b", "a@example.test")}, "Changed fault destination")
    return next(key for user, _, key in rows if user == "local-b")


class Receiver:
    def __init__(self):
        self.ids = {}
        self.records = {}
        self.checkpoints = []
        self._sidecars = {}

    def bind(self, client):
        for opts in USERS.values():
            reassignment.status(client, opts["user"], opts["alias"], "bound")
            client.mailbox(expected=[], **opts)

    def observe(self, client, wires, case_id=None, attempt=None):
        """Count both boxes after each handoff. Keep all native identifiers in memory."""
        client.mailbox(expected=[], **USERS["SIM-A"])
        labels = {key.removesuffix("-Delivery") + "-Copy": key for key in wires}
        box = client.mailbox(expected=list(labels), **USERS["SIM-B"])
        ids = {labels[label]: item["id"] for label, item in box.items()}
        require(self.ids.items() <= ids.items() and len(set(ids.values())) == len(ids)
                and all(item["read"] is False for item in box.values()), "Receiver identity or read state changed")
        new = set(ids) - set(self.ids)
        if case_id is None:
            require(not new, "Restart added a fault delivery")
        else:
            require(new <= {case_id + "-Delivery"}, "Copy arrived under a different attempt")
            self.checkpoints.append(dict(case_id=case_id, attempt=attempt, new_copies=len(new), total=len(ids)))
        for key in (new if case_id is not None else ids):
            opts = dict(USERS["SIM-B"], id=ids[key])
            wire = client.http("GET", "/emails/{id}/raw", **opts)
            require(wire == wires[key], "Different fault payload in personal API")
            row = decode(key, wire)
            files = client.get("/emails/{id}", **opts)["attachments"]
            require(len(files) == 1 and files[0]["fileName"] == key.removesuffix("-Delivery") + "-Event.ics",
                    "Invalid fault attachment")
            content = client.http("GET", "/emails/{id}/attachments/{filename}",
                                  filename=quote(files[0]["generatedFileName"], safe=""), **opts)
            require(_digest(content) == row["ics_sha256"], "Personal calendar differs")
            self.records[key] = row
        self.ids = ids

    def stopped(self, root, wires):
        owner = _binding(root)
        mail = root / "mail"
        meta = mail / ".owlmail-meta"
        require(set(wires) == set(self.ids) == set(self.records) and len(self.ids) == 7
                and {p.stem for p in mail.glob("*.eml")} == set(self.ids.values()) ==
                {p.stem for p in meta.glob("*.json")}, "Stopped fault inventory mismatch")
        transactions, sidecars = set(), {}
        for key, native in self.ids.items():
            wire = (mail / (native + ".eml")).read_bytes()
            require(wire == wires[key] and decode(key, wire) == self.records[key], "Stored fault message differs")
            row = check.read(meta / (native + ".json"))
            own, env = row["ownership"], row["envelope"]
            tx = own["transactionId"]
            require(row["id"] == native and row["read"] is False and row["version"] == 4
                    and row["smtpTransaction"] is True and own["ingestAccountId"] == "gorge"
                    and own["mailboxId"] == owner and own["routeRevisions"] == [1]
                    and type(own["routeRevisions"][0]) is int
                    and env["from"] == fault_transport.SENDER
                    and own["matchedRecipients"] == env["to"] == [fault_transport.RECIPIENT]
                    and isinstance(tx, str) and tx and tx not in transactions, "Fault ownership mismatch")
            transactions.add(tx)
            files = row["attachments"]
            require(len(files) == 1, "Unexpected calendar count")
            name = files[0]["generatedFileName"]
            directory = mail / native
            require(Path(name).name == name and name.endswith(".ics") and files[0]["storage"] == "local"
                    and [p.name for p in directory.iterdir()] == [name], "Unexpected calendar directory")
            content = (directory / name).read_bytes()
            require(len(content) == files[0]["size"] and _digest(content) == files[0]["contentSha256"]
                    == self.records[key]["ics_sha256"], "Changed calendar after stop")
            sidecars[key] = row
        require(not self._sidecars or self._sidecars == sidecars, "Restart changed fault metadata")
        self._sidecars = sidecars
