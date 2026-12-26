"""T16.1. One fictional calendar notification in a disposable SQLite database."""
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic
from typing import NamedTuple

from rehearsal_common import require_mock


ROUTES = {"a@orchard.test": "SIM-A", "b@orchard.test": "SIM-B"}
RECIPIENT = "b@orchard.test"
COPY = "SIM-Copy-B-01"
ICS = (b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//SIM-Orchard//EN\r\n"
       b"BEGIN:VEVENT\r\nUID:SIM-Event-01\r\nDTSTAMP:20270110T010000Z\r\n"
       b"DTSTART:20270110T030000Z\r\nSUMMARY:SIM-01\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")

# One logical job combines preparation and submission for this single-message model.
SCHEMA = """
PRAGMA user_version = 1;
CREATE TABLE policy(version INTEGER, recovery INTEGER, silent INTEGER, authorized TEXT);
INSERT INTO policy VALUES (1, 1, 0, 'SIM-B');
CREATE TABLE mail(mail_id TEXT PRIMARY KEY, event_id TEXT UNIQUE, sender TEXT, recipient TEXT,
                  body BLOB, ics BLOB, php_revision INTEGER DEFAULT 0);
CREATE TABLE outbox(outbox_id TEXT PRIMARY KEY, mail_id TEXT UNIQUE REFERENCES mail, relayed INTEGER DEFAULT 0);
CREATE TABLE task(task_id TEXT PRIMARY KEY, outbox_id TEXT UNIQUE REFERENCES outbox,
                  queue TEXT, worker TEXT, expires REAL, finished INTEGER DEFAULT 0);
CREATE TABLE ledger(delivery_id TEXT PRIMARY KEY, task_id TEXT UNIQUE REFERENCES task, state TEXT,
                    revision INTEGER, pending INTEGER DEFAULT 0);
CREATE TABLE attempt(delivery_id TEXT REFERENCES ledger, attempt INTEGER, outcome TEXT,
                     PRIMARY KEY(delivery_id, attempt));
CREATE TABLE inbox(copy_id TEXT PRIMARY KEY, delivery_id TEXT UNIQUE REFERENCES ledger,
                   owner TEXT, target TEXT, body BLOB, ics BLOB);
"""
TRACE = """
SELECT event_id,mail_id,outbox_id,task_id,delivery_id,copy_id,revision,attempt,state,
       owner,queue,worker,target,php_revision,pending,inbox.body,inbox.ics,expires,recipient,sender
FROM mail JOIN outbox USING(mail_id) JOIN task USING(outbox_id) JOIN ledger USING(task_id)
JOIN attempt USING(delivery_id) JOIN inbox USING(delivery_id)
WHERE relayed=1 AND finished=1 AND outcome=state AND mail.body=inbox.body AND mail.ics=inbox.ics
"""


def _open(path):
    db = sqlite3.connect(path, timeout=2)
    db.execute("PRAGMA foreign_keys = ON")
    return closing(db)


def _preflight(db, settings):
    if (settings["delivery_mode"] != "native" or not settings["automatic_consumption"]
            or not settings["persistent_ledger"] or not settings["result_writeback"]
            or {settings[k] for k in ("phorge_db_ref", "outbox_db_ref", "mailer_db_ref")} != {"SIM-Meta"}
            or settings["smtp_backend_count"] != 1 or settings["smtp_target_ref"] != "SIM-Owl"
            or settings["domain_ref"] != "SIM-Domain" or not settings["implicit_tls"]
            or not settings["no_external_fallback"]):
        raise ValueError("Invalid mock topology")
    try:
        db.execute(TRACE + " LIMIT 0")
        caps = db.execute("SELECT version,recovery FROM policy").fetchall()
        db.execute("SELECT silent,authorized FROM policy LIMIT 0")
        if db.execute("PRAGMA user_version").fetchone() != (1,) or caps != [(1, 1)]:
            raise ValueError("Incompatible mock capabilities")
    except sqlite3.Error as exc:
        raise ValueError("Incomplete mock schema") from exc


def _publish(db):
    with db:
        db.execute("INSERT INTO mail(mail_id,event_id,sender,recipient,body,ics) "
                   "VALUES ('SIM-Mail-01','SIM-Event-01','SIM-A',?,?,?)",
                   (RECIPIENT, ("Mock content for " + COPY).encode(), ICS))
        db.execute("INSERT INTO outbox(outbox_id,mail_id) VALUES ('SIM-Outbox-01','SIM-Mail-01')")


def _claim(db, settings):
    with db:
        db.execute("INSERT INTO task(task_id,outbox_id,queue) "
                   "SELECT 'SIM-Task-01',outbox_id,? FROM outbox WHERE relayed=0",
                   (settings["queue_ref"],))
        db.execute("UPDATE outbox SET relayed=1 WHERE relayed=0")
        claimed = db.execute("UPDATE task SET worker=?,expires=? "
                             "WHERE queue=? AND finished=0 AND worker IS NULL",
                             (settings["consumer_ref"], monotonic() + 15, settings["queue_ref"]))
        if claimed.rowcount != 1:
            raise ValueError("No available mock task")
        db.execute("INSERT INTO ledger(delivery_id,task_id,state,revision) "
                   "SELECT 'SIM-Delivery-01',task_id,'prepared',0 FROM task")


def _submit(db, settings, routes):
    with db:
        db.execute("BEGIN IMMEDIATE")
        rows = db.execute("SELECT sender,recipient,body,ics,delivery_id FROM task JOIN outbox USING(outbox_id) "
                          "JOIN mail USING(mail_id) JOIN ledger USING(task_id) "
                          "WHERE worker=? AND expires>? AND finished=0 AND state='prepared'",
                          (settings["consumer_ref"], monotonic())).fetchall()
        if len(rows) != 1:
            raise ValueError("Inactive mock lease")
        sender, recipient, body, ics, delivery_id = rows[0]
        policy = db.execute("SELECT silent,authorized FROM policy").fetchall()
        if (sender != "SIM-A" or recipient != RECIPIENT or routes.get(recipient) != "SIM-B"
                or policy != [(0, routes[recipient])]):
            raise ValueError("Mock submission not authorized")
        db.execute("UPDATE ledger SET state='submitting',revision=revision+1 WHERE delivery_id=?", (delivery_id,))
        db.execute("INSERT INTO attempt VALUES (?,1,'submitting')", (delivery_id,))
    # The only receiver is a local row. No transport client or credentials exist.
    with db:
        db.execute("INSERT INTO inbox VALUES (?,?,?,?,?,?)",
                   (COPY, delivery_id, routes[recipient], settings["smtp_target_ref"], body, ics))
        db.execute("UPDATE attempt SET outcome='accepted' WHERE delivery_id=?", (delivery_id,))
        db.execute("UPDATE ledger SET state='accepted',revision=revision+1,pending=1 WHERE delivery_id=?",
                   (delivery_id,))
        db.execute("UPDATE task SET finished=1 WHERE worker=? AND finished=0", (settings["consumer_ref"],))


def _consume(path, settings, routes, ready, published):
    try:
        with _open(path) as db:
            _preflight(db, settings)
            ready.set_result(True)
            if not published.result(timeout=5):
                return  # The producer rolled back. No task may be leased.
            _claim(db, settings)
            _submit(db, settings, routes)
    except Exception as exc:
        if not ready.done():
            ready.set_exception(exc)
        raise


def _project(db):
    """Reapply a pending result without invoking the submission path."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        pending = db.execute("SELECT delivery_id,mail_id,revision FROM ledger JOIN task USING(task_id) "
                             "JOIN outbox USING(outbox_id) WHERE pending=1 AND state='accepted'").fetchall()
        for identity, mail_id, revision in pending:
            db.execute("UPDATE mail SET php_revision=? WHERE mail_id=? AND php_revision<?",
                       (revision, mail_id, revision))
            db.execute("UPDATE ledger SET pending=0 WHERE delivery_id=? AND revision=?", (identity, revision))
        return len(pending)


class Payload(NamedTuple):
    body: bytes
    ics: bytes


def _report(path):
    # Interrupt between acceptance and PHP projection. Reopen again after repair.
    with _open(path) as db:
        before = db.execute("SELECT revision,pending,php_revision FROM ledger,mail").fetchall()
        if before != [(2, 1, 0)]:
            raise ValueError("Missing pending mock receipt")
        if _project(db) != 1 or _project(db) != 0:
            raise ValueError("Unexpected projection replay")
    with _open(path) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(TRACE).fetchall()
        counts = db.execute("SELECT (SELECT count(*) FROM inbox),(SELECT count(*) FROM attempt)").fetchone()
        if len(rows) != 1 or tuple(counts) != (1, 1):
            raise ValueError("Unexpected mock copy or attempt count")
        row = rows[0]
        if (row["state"] != "accepted" or row["pending"] or row["php_revision"] != row["revision"]
                or row["recipient"] != RECIPIENT or row["sender"] != "SIM-A"
                or row["owner"] != "SIM-B" or row["target"] != "SIM-Owl" or row["ics"] != ICS):
            raise ValueError("Mock receipt mismatch")
        keys = ("event_id", "mail_id", "outbox_id", "task_id", "delivery_id", "copy_id",
                "revision", "attempt", "state")
        report = {
            "kind": "mock", "live_delivery": False, "record": {key: row[key] for key in keys},
            "owner": row["owner"], "copies": counts[0], "attempts": counts[1],
            "queue_ref": row["queue"], "consumer_ref": row["worker"], "smtp_target_ref": row["target"],
            "projection_revision": row["php_revision"], "projection_pending_before": bool(before[0][1]),
            "projection_pending_after": bool(row["pending"]), "writeback_only": True,
            "copy_sha256": sha256(row["body"]).hexdigest(), "ics_sha256": sha256(row["ics"]).hexdigest(),
        }
        # Only the hashes enter the public report. Restore the actual received bytes.
        return report, Payload(row["body"], row["ics"])


def run(data, verified_routes):
    """Publish a single SIM-01 event and wait for the independent mock consumer."""
    require_mock(data)
    if verified_routes != ROUTES:
        raise ValueError("Expected both verified SIM-01 routes")
    settings = data["T16.0"].copy()
    ready, published = Future(), Future()
    try:
        with TemporaryDirectory(prefix="owlmail-t16-") as scratch:
            path = Path(scratch) / "mock.sqlite"
            with _open(path) as producer, ThreadPoolExecutor(max_workers=1) as pool:
                producer.executescript(SCHEMA)
                worker = pool.submit(_consume, path, settings, dict(verified_routes), ready, published)
                committed = False
                try:
                    ready.result(timeout=5)
                    _publish(producer)
                    committed = True
                finally:
                    published.set_result(committed)
                worker.result(timeout=10)
            return _report(path)
    except (OSError, sqlite3.Error, FutureTimeout) as exc:
        raise ValueError("Mock delivery failed") from exc
