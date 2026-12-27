"""T16.2. Replay just the explicit-history calendar series in a fresh SIM-01 outbox."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import context19
import delivery_mock as first
import notifications_mock as model
from policy_matrix import ROUTES
from rehearsal_common import require_mock
import review_decision
import signoff


# Parsed primary series from the original notifications_mock. The comparison
# policy and the single-message T16.1 ledger never enter this database.
MODEL_SHA256 = "6ec8b5aae3940a5a7bc2a82b4bf71e65d1b911078fe9399c4745eeb9663cc5f6"

# T16.1 has one mail per event. Here a shared event has two independent jobs.
SCHEMA = """
CREATE TABLE audience(event_id TEXT, subject TEXT, publication_id TEXT, PRIMARY KEY(event_id,subject));
CREATE TABLE mail(mail_id TEXT PRIMARY KEY, event_id TEXT, subject TEXT, recipient TEXT, wire BLOB,
                  php_revision INTEGER DEFAULT 0, UNIQUE(event_id,subject),
                  FOREIGN KEY(event_id,subject) REFERENCES audience);
CREATE TABLE outbox(outbox_id TEXT PRIMARY KEY, mail_id TEXT UNIQUE REFERENCES mail, relayed INTEGER DEFAULT 0);
CREATE TABLE task(task_id TEXT PRIMARY KEY, outbox_id TEXT UNIQUE REFERENCES outbox,
                  queue TEXT, worker TEXT, expires REAL, finished INTEGER DEFAULT 0);
CREATE TABLE ledger(delivery_id TEXT PRIMARY KEY, task_id TEXT UNIQUE REFERENCES task, state TEXT,
                    revision INTEGER, pending INTEGER DEFAULT 0);
CREATE TABLE attempt(delivery_id TEXT PRIMARY KEY REFERENCES ledger, attempt INTEGER, submitted REAL, outcome TEXT);
CREATE TABLE receipt(receipt_id TEXT PRIMARY KEY, delivery_id TEXT UNIQUE REFERENCES ledger,
                     copy_id TEXT UNIQUE, copy_sha256 TEXT, ics_sha256 TEXT);
"""
TRACE = """
SELECT * FROM audience JOIN mail USING(event_id,subject) JOIN outbox USING(mail_id)
JOIN task USING(outbox_id) JOIN ledger USING(task_id)
JOIN attempt USING(delivery_id) JOIN receipt USING(delivery_id)
"""


def _check(ok):
    if not ok:
        raise ValueError("Inconsistent SIM-01 calendar delivery")


def _reference(data, tasks, root):
    require_mock(data)
    reference = signoff.run()
    # Reconcile the review with all four current inputs, including the T16.1
    # acknowledgement and projection. A summary flag alone cannot authorize a run.
    review = review_decision.review(data, reference, tasks)
    _check(signoff._digest(review) == signoff._digest(tasks["T02.3"]))
    routes = model._routes(reference)
    for address, user in routes.items():
        route = review["scope"]["routes"][ROUTES[address]]
        _check(route["owner"] == user and route["state"] == "bound")
    primary = model._policy(root / "reference.sqlite", model.PRIMARY, routes)
    _check(signoff._digest(primary) == MODEL_SHA256)
    return primary


def _check_message(row, wire):
    _check(model._digest(wire) == row["copy_sha256"]
           and model._inspect(wire, row["event_id"], row["recipient"]) == row["ics_sha256"]
           and row["ics_filename"] == row["event_id"] + ".ics")


def _publish(db, events, rows):
    with db:
        for event in events:
            recipients = [r for r in rows if r["event_id"] == event["event_id"]]
            _check([r["subject"] for r in recipients] == event["audience"]
                   and [r["delivery_id"] for r in recipients] == event["delivery_ids"])
            db.executemany("INSERT INTO audience VALUES (?,?,?)",
                           [(event["event_id"], user, event["publication_id"]) for user in event["audience"]])
        for r in rows:
            wire = model._mime(r["event_id"], r["recipient"])
            _check_message(r, wire)
            db.execute("INSERT INTO mail(mail_id,event_id,subject,recipient,wire) VALUES (?,?,?,?,?)",
                       (r["mail_id"], r["event_id"], r["subject"], r["recipient"], wire))
            db.execute("INSERT INTO outbox(outbox_id,mail_id) VALUES (?,?)", (r["outbox_id"], r["mail_id"]))


def _claim(db, cfg, row):
    with db:
        claimed = db.execute("UPDATE outbox SET relayed=1 WHERE outbox_id=? AND mail_id=? AND relayed=0",
                             (row["outbox_id"], row["mail_id"]))
        _check(claimed.rowcount == 1)
        db.execute("INSERT INTO task(task_id,outbox_id,queue,worker,expires) VALUES (?,?,?,?,?)",
                   (row["task_id"], row["outbox_id"], cfg["queue_ref"], cfg["consumer_ref"], monotonic() + 15))
        db.execute("INSERT INTO ledger(delivery_id,task_id,state,revision) VALUES (?,?,'prepared',0)",
                   (row["delivery_id"], row["task_id"]))


def _prepare(db, cfg, row):
    with db:
        db.execute("BEGIN IMMEDIATE")
        jobs = db.execute("""
            SELECT event_id,subject,recipient,wire,expires FROM mail JOIN audience USING(event_id,subject)
            JOIN outbox USING(mail_id) JOIN task USING(outbox_id) JOIN ledger USING(task_id)
            WHERE delivery_id=? AND task_id=? AND mail_id=? AND outbox_id=? AND relayed=1 AND finished=0
            AND worker=? AND queue=? AND state='prepared' AND revision=0 AND pending=0 AND php_revision=0
        """, (row["delivery_id"], row["task_id"], row["mail_id"], row["outbox_id"],
              cfg["consumer_ref"], cfg["queue_ref"])).fetchall()
        _check(len(jobs) == 1)
        event, subject, address, wire, expires = jobs[0]
        _check((event, subject, address) == (row["event_id"], row["subject"], row["recipient"])
               and model.ADDRESSES[subject] == address)
        _check_message(row, wire)
        submitted = monotonic()
        _check(submitted < expires)
        db.execute("UPDATE ledger SET state='submitting',revision=1 WHERE delivery_id=?", (row["delivery_id"],))
        db.execute("INSERT INTO attempt VALUES (?,1,?,'submitting')", (row["delivery_id"], submitted))
    return wire


def _consume(path, cfg, rows, send):
    # An independent connection sees only committed work. Never retry a failed
    # callback: a transport exception cannot establish non-delivery.
    with first._open(path) as db:
        deadline = monotonic() + 5
        while not db.execute("SELECT 1 FROM outbox WHERE relayed=0").fetchone():
            _check(monotonic() < deadline)
            sleep(0.01)
        ids = db.execute("SELECT outbox_id FROM outbox WHERE relayed=0 ORDER BY rowid").fetchall()
        _check(ids == [(r["outbox_id"],) for r in rows])
        for row in rows:
            _claim(db, cfg, row)
            wire = _prepare(db, cfg, row)
            _check(send(deepcopy(row), wire) is not False)
            with db:
                identity = row["delivery_id"]
                db.execute("INSERT INTO receipt VALUES (?,?,?,?,?)",
                           (row["receipt_id"], identity, row["copy_id"], model._digest(wire),
                            model._inspect(wire, row["event_id"], row["recipient"])))
                db.execute("UPDATE attempt SET outcome='accepted' WHERE delivery_id=?", (identity,))
                db.execute("UPDATE ledger SET state='accepted',revision=2,pending=1 WHERE delivery_id=?", (identity,))
                db.execute("UPDATE task SET finished=1 WHERE task_id=?", (row["task_id"],))
    # A second pass over the accepted results has no work and no transport.
    with first._open(path) as db:
        _check(first._project(db) == len(rows) and first._project(db) == 0)


def _traces(db, cfg, primary):
    db.row_factory = sqlite3.Row
    for table in ("audience", "mail", "outbox", "task", "ledger", "attempt", "receipt"):
        _check(db.execute("SELECT count(*) FROM " + table).fetchone()[0] == 8)
    publications = {item["event_id"]: item["publication_id"] for item in primary["events"]}
    rows = {r["delivery_id"]: r for r in db.execute(TRACE)}
    _check(len(rows) == 8)
    result = {}
    for expected in primary["receipts"]:
        r = rows[expected["delivery_id"]]
        linked = ("event_id", "subject", "recipient", "mail_id", "outbox_id", "task_id", "copy_id",
                  "receipt_id", "attempt", "state", "revision", "copy_sha256", "ics_sha256")
        _check(all(r[key] == expected[key] for key in linked)
               and r["publication_id"] == publications[r["event_id"]]
               and r["queue"] == cfg["queue_ref"] and r["worker"] == cfg["consumer_ref"]
               and 0 < r["submitted"] < r["expires"] and r["relayed"] == r["finished"] == 1
               and r["attempt"] == 1 and r["outcome"] == r["state"] == "accepted"
               and r["php_revision"] == r["revision"] == 2 and r["pending"] == 0)
        _check_message(expected, r["wire"])
        result[r["delivery_id"]] = dict(publication_id=r["publication_id"], task_id=r["task_id"],
                                        queue_ref=r["queue"], consumer_ref=r["worker"], lease_valid=True,
                                        smtp_target_ref=cfg["smtp_target_ref"], attempt=r["attempt"],
                                        state=r["state"], receipt_id=r["receipt_id"], copy_id=r["copy_id"],
                                        projection_revision=r["php_revision"], projection_pending=False)
    return result


def _public(row):
    return dict({k: v for k, v in row.items() if k != "recipient"}, route=ROUTES[row["recipient"]])


def exercise(data, tasks, send, login, after_post):
    """Use the caller's isolated SIM-01 receiver. Callbacks raise on any failure."""
    with TemporaryDirectory(prefix="sim01-calendar-") as tmp:
        root = Path(tmp).resolve()
        primary = _reference(data, tasks, root)
        cfg = data["T16.0"].copy()
        review_id = tasks["T02.3"]["review_sha256"]
        delivery_id = signoff._digest(tasks["T16.1"])
        events, receipts, control = primary["events"], primary["receipts"], primary["control"]
        path = root / "calendar.sqlite"
        with first._open(path) as db, ThreadPoolExecutor(max_workers=1) as pool:
            db.executescript(SCHEMA)
            for phase, checkpoint in (("pre", login), ("post", after_post)):
                rows = [r for r in receipts if r["phase"] == phase]
                worker = pool.submit(_consume, path, cfg, rows, send)
                _publish(db, [e for e in events if e["phase"] == phase], rows)
                worker.result(timeout=60)
                checkpoint()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            traces = _traces(db, cfg, primary)

    # Separate envelope and run ID. It must never count as a ninth notification.
    wire = model._mime(control["run_id"])
    _check(model._inspect(wire, control["run_id"]) is None
           and all(model._digest(wire) == r["copy_sha256"] for r in control["copies"]))
    _check(send(deepcopy(control), wire) is not False)
    counts = dict(events=len(events), notifications=len(traces), ics=sum(bool(r["ics_sha256"]) for r in receipts),
                  control_messages=1, control_copies=len(control["copies"]))
    return dict(kind="mock", task="T16.2", run_ref=data["common"]["run_ref"], policy=model.PRIMARY,
                model_sha256=MODEL_SHA256, review_sha256=review_id, first_delivery_sha256=delivery_id,
                events=events, receipts=[_public(r) for r in receipts],
                control=dict(run_id=control["run_id"], copies=[_public(r) for r in control["copies"]]),
                traces=traces, counts=counts, live_delivery=False, target_tested=False,
                release_approved=False, public_gate="keep_closed")


def offline(data, tasks):
    return exercise(data, tasks, lambda row, wire: None, lambda: None, lambda: None)
