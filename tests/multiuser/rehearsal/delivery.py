"""T16.1. One SIM-01 publication, one independent consumer, one observed copy."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
import smtplib
import sqlite3
import ssl
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import quote

import context19  # Install the shared lab and preflight import paths first.
import delivery_mock as model
import evidence
import lab
import native_delivery
from rehearsal_common import require_mock


BODY = ("Mock content for " + model.COPY).encode()
FILE = model.COPY + ".ics"
DELIVERY = "SIM-Delivery-01"
HEADER = "X-OwlMail-Delivery-ID"
SENDER, RECIPIENT = "a@example.test", "b@example.test"
LOOPBACK = "implicit_tls_loopback"
DB = Path("upstream/metamta.sqlite")
# Persist the interruption boundary so a restored copy can be checked read-only.
CHECKPOINT = """
CREATE TABLE interrupted(transport TEXT, delivery_id TEXT PRIMARY KEY REFERENCES ledger,
                         submitted REAL, revision INTEGER, pending INTEGER,
                         php_revision INTEGER, attempts INTEGER);
CREATE TABLE projection(mail_id TEXT PRIMARY KEY REFERENCES mail,
                        delivery_id TEXT UNIQUE REFERENCES ledger, revision INTEGER, state TEXT);
CREATE TRIGGER capture_projection AFTER UPDATE OF php_revision ON mail BEGIN
    INSERT INTO projection
    SELECT NEW.mail_id,delivery_id,NEW.php_revision,state
    FROM outbox JOIN task USING(outbox_id) JOIN ledger USING(task_id)
    WHERE mail_id=NEW.mail_id AND pending=1;
END;
"""


def _require(ok):
    if not ok:
        raise ValueError("Inconsistent SIM-01 first delivery")


def _message(identity, body, ics):
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"], msg["To"] = SENDER, RECIPIENT
    msg["Subject"], msg[HEADER] = model.COPY, identity
    msg.set_content(body, maintype="text", subtype="plain", cte="base64", params={"charset": "utf-8"})
    msg.add_attachment(ics, maintype="text", subtype="calendar", cte="base64", filename=FILE)
    return msg.as_bytes()


@contextmanager
def _session(client):
    _require(lab.HOST == "127.0.0.1" and type(client.smtps) is int and 0 < client.smtps < 65536
             and client.tls.check_hostname and client.tls.verify_mode == ssl.CERT_REQUIRED)
    with closing(smtplib.SMTP_SSL(lab.HOST, client.smtps, local_hostname="localhost",
                                  timeout=8, context=client.tls)) as smtp:
        _require(smtp.login("gorge", client.password)[0] == 235)
        yield smtp
        # QUIT is cleanup. A disconnect here cannot undo a successful DATA response.
        try:
            smtp.quit()
        except OSError:
            pass


def check_listener(client):
    """Verify the recovered endpoint and account without submitting another message."""
    with _session(client) as smtp:
        _require(smtp.noop()[0] == 250)


def _send(client, wire):
    with _session(client) as smtp:
        _require(smtp.sendmail(SENDER, [RECIPIENT], wire) == {})


def _receive(client, wire):
    if client is not None:
        client.mailbox("a", [])
        item = client.mailbox("b", [model.COPY])[model.COPY]
        wire = client.http("GET", "/emails/{id}/raw", "b", id=item["id"])
        files = item["attachments"]
        _require(len(files) == 1 and files[0]["fileName"] == FILE)
        download = client.http("GET", "/emails/{id}/attachments/{filename}", "b", id=item["id"],
                               filename=quote(files[0]["generatedFileName"], safe=""))
        _require(download == model.ICS)
    msg = BytesParser(policy=policy.default).parsebytes(wire)
    return str(msg["Subject"]), str(msg[HEADER]), check_message(msg)


def check_message(msg):
    """Check both the HTTP copy and the independent EML after cold restore."""
    for key, value in (("Subject", model.COPY), (HEADER, DELIVERY), ("From", SENDER), ("To", RECIPIENT)):
        _require(msg.get_all(key) == [value])
    parts = list(msg.iter_parts())
    _require(msg.get_content_type() == "multipart/mixed" and len(parts) == 2
             and parts[0].get_content_type() == "text/plain"
             and parts[1].get_content_type() == "text/calendar" and parts[1].is_attachment()
             and parts[1].get_filename() == FILE)
    payload = model.Payload(*(part.get_payload(decode=True) for part in parts))
    _require(payload == (BODY, model.ICS) and not any(part.defects for part in msg.walk()))
    return payload


def _prepare(db, settings):
    with db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("""
            SELECT delivery_id,sender,recipient,body,ics,expires,silent,authorized
            FROM task JOIN outbox USING(outbox_id) JOIN mail USING(mail_id)
            JOIN ledger USING(task_id) CROSS JOIN policy
            WHERE queue=? AND worker=? AND finished=0 AND state='prepared' AND revision=0
        """, (settings["queue_ref"], settings["consumer_ref"])).fetchall()
        _require(len(rows) == 1)
        identity, sender, recipient, body, ics, expires, silent, owner = rows[0]
        _require((identity, sender, recipient, body, ics) == (DELIVERY, "SIM-A", model.RECIPIENT, BODY, model.ICS)
                 and silent == 0 and model.ROUTES.get(recipient) == owner == "SIM-B")
        wire = _message(identity, body, ics)
        submitted = monotonic()
        _require(submitted < expires)
        db.execute("UPDATE ledger SET state='submitting', revision=1 WHERE delivery_id=?", (identity,))
        db.execute("INSERT INTO attempt VALUES (?,1,'submitting')", (identity,))
    return wire, submitted


def _scheduler(path, settings, client):
    # Poll only committed work. No producer notification or step-by-step commands.
    with model._open(path) as db:
        model._preflight(db, settings)
        deadline = monotonic() + 5
        while not db.execute("SELECT 1 FROM outbox WHERE relayed=0").fetchone():
            _require(monotonic() < deadline)
            sleep(0.02)
        model._claim(db, settings)
        wire, submitted = _prepare(db, settings)
        if client is not None:
            _send(client, wire)
        with db:
            db.execute("UPDATE attempt SET outcome='accepted' WHERE delivery_id=?", (DELIVERY,))
            db.execute("UPDATE ledger SET state='accepted',revision=2,pending=1 WHERE delivery_id=?", (DELIVERY,))
            db.execute("UPDATE task SET finished=1 WHERE worker=?", (settings["consumer_ref"],))
            db.execute("""INSERT INTO interrupted
                          SELECT ?,delivery_id,?,revision,pending,php_revision,(SELECT count(*) FROM attempt)
                          FROM ledger CROSS JOIN mail""", (LOOPBACK if client is not None else "offline", submitted))

    # Drop the connection before PHP projection. Recovery has no SMTP dependency.
    with model._open(path) as db:
        _require(db.execute("SELECT revision,pending,php_revision FROM ledger,mail").fetchall() == [(2, 1, 0)])
        _require(model._project(db) == 1 and model._project(db) == 0)
    return wire if client is None else None


def inspect(root):
    """Verify a closed, possibly relocated SIM-01 database without mutating it."""
    data = context19.load()
    with closing(sqlite3.connect((root / DB).as_uri() + "?mode=ro", uri=True)) as db:
        model._preflight(db, data["T16.0"])
        for table in ("mail", "outbox", "task", "ledger", "attempt", "inbox", "interrupted", "projection"):
            _require(db.execute("SELECT count(*) FROM " + table).fetchone() == (1,))
        db.row_factory = sqlite3.Row
        rows = db.execute(model.TRACE).fetchall()
        _require(len(rows) == 1)
        r = rows[0]
        p = db.execute("SELECT body,ics,authorized,silent FROM mail,policy").fetchone()
        before = db.execute("SELECT * FROM interrupted").fetchone()
        view = db.execute("SELECT * FROM projection").fetchone()
    keys = ("event_id", "mail_id", "outbox_id", "task_id", "delivery_id", "copy_id", "revision", "attempt", "state")
    record = {key: r[key] for key in keys}
    _require(tuple(record.values()) == ("SIM-Event-01", "SIM-Mail-01", "SIM-Outbox-01", "SIM-Task-01",
                                       DELIVERY, model.COPY, 2, 1, "accepted"))
    _require((r["sender"], r["recipient"], r["body"], r["ics"]) == ("SIM-A", model.RECIPIENT, BODY, model.ICS)
             and before["transport"] in ("offline", LOOPBACK) and before["delivery_id"] == DELIVERY
             and (before["revision"], before["pending"], before["php_revision"], before["attempts"]) == (2, 1, 0, 1)
             and r["pending"] == 0 and r["php_revision"] == view["revision"])
    copy_hash, ics_hash = sha256(r["body"]).hexdigest(), sha256(r["ics"]).hexdigest()
    trace = dict(
        schema_version=1, kind="mock", inventory_sha256=evidence.inventory_digest(data),
        producer=dict(source_ref="SIM-Producer", event_ref=r["event_id"], mail_ref=r["mail_id"],
                      outbox_ref=r["outbox_id"], owner_ref=p["authorized"],
                      body_sha256=sha256(p["body"]).hexdigest(), ics_sha256=sha256(p["ics"]).hexdigest()),
        worker=dict(source_ref="SIM-Consumer", queue_ref=r["queue"], consumer_ref=r["worker"],
                    outbox_ref=r["outbox_id"], task_ref=r["task_id"], delivery_ref=r["delivery_id"],
                    lease_valid=0 < before["submitted"] < r["expires"], authorized=p["silent"] == 0),
        ledger=dict(source_ref="SIM-Ledger", delivery_ref=r["delivery_id"], task_ref=r["task_id"],
                    attempts=r["attempt"], revision=r["revision"], state=r["state"], smtp_target_ref=r["target"]),
        receiver=dict(source_ref="SIM-Receiver", delivery_ref=r["delivery_id"], copy_ref=r["copy_id"],
                      owner_ref=r["owner"], copies=len(rows), body_sha256=copy_hash, ics_sha256=ics_hash),
        projection=dict(source_ref="SIM-Writeback", mail_ref=view["mail_id"], delivery_ref=view["delivery_id"],
                        revision=view["revision"], state=view["state"], pending=bool(r["pending"])),
    )
    return dict(kind="mock", task="T16.1", transport=before["transport"], record=record, owner=r["owner"],
                copies=len(rows), attempts=r["attempt"], queue_ref=r["queue"], consumer_ref=r["worker"],
                smtp_target_ref=r["target"], projection_revision=r["php_revision"], projection_pending_before=True,
                projection_pending_after=False, writeback_only=True, copy_sha256=copy_hash, ics_sha256=ics_hash,
                trace=trace, verification=native_delivery.verify(data, trace, mock=True),
                live_delivery=False, target_tested=False, release_approved=False)


def _run(data, root, client):
    require_mock(data)
    if client is not None:
        client.mailbox("a", [])
        client.mailbox("b", [])
    path = root / DB
    path.parent.mkdir(mode=0o700)  # Never replay into an existing ledger.
    with model._open(path) as producer, ThreadPoolExecutor(max_workers=1) as pool:
        producer.executescript(model.SCHEMA + CHECKPOINT)
        worker = pool.submit(_scheduler, path, data["T16.0"].copy(), client)
        model._publish(producer)
        wire = worker.result(timeout=25)
    copy, identity, payload = _receive(client, wire)
    with model._open(path) as db, db:
        db.execute("INSERT INTO inbox VALUES (?,?,?,?,?,?)",
                   (copy, identity, "SIM-B", data["common"]["inbox_ref"], *payload))
    return inspect(root)


def offline(data):
    with TemporaryDirectory(prefix="sim01-first-") as tmp:
        return _run(data, Path(tmp).resolve(), None)


def live(client, root):
    _require(client is not None and root.is_absolute())
    return _run(context19.load(), root, client)
