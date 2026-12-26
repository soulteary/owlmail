"""T16.2. Synthetic calendar mail, scoped mailbox queries and a stopped-store check."""
from contextlib import closing
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import SMTP
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

import signoff
from history_mock import A, B, NEW, ORIGINAL, OTHER
from rehearsal_common import FIXTURE_SHA256, require_mock
from scope_mock import PRIMARY, COMPARISON


ADDRESSES = {A: NEW, B: ORIGINAL}
GROUPS = {"A": [A], "B": [B], "AB": [A, B]}
SCHEMA = """
CREATE TABLE audience(event TEXT, subject TEXT, PRIMARY KEY(event,subject));
CREATE TABLE ledger(delivery TEXT PRIMARY KEY, event TEXT, subject TEXT, digest TEXT, ics TEXT,
                    state TEXT, revision INTEGER, attempt INTEGER, UNIQUE(event,subject),
                    FOREIGN KEY(event,subject) REFERENCES audience);
CREATE TABLE inbox(seq INTEGER PRIMARY KEY, id TEXT UNIQUE, delivery TEXT UNIQUE REFERENCES ledger,
                   recipient TEXT, owner TEXT, raw BLOB, run TEXT, seen INTEGER DEFAULT 0);
"""


def _check(condition):
    if not condition:
        raise ValueError("SIM-01 notification mismatch")


def _digest(payload):
    return sha256(payload).hexdigest()


def _routes(review):
    _check(review["inventory_sha256"] == FIXTURE_SHA256 and review["task"] == "T02.3"
           and review["kind"] == "mock" and review["target_tested"] is False
           and review["scope"]["simulated_policies"] == [PRIMARY] and not review["scope"]["approved_policies"])
    routes = review["ownership"]["routes"]
    active = {addr: row["owner"] for addr, row in routes.items() if row["state"] == "bound"}
    _check(active == {NEW: A, ORIGINAL: B} and routes[OTHER]["state"] == "blocked"
           and all(review["participants"][user]["current_address"] == addr for addr, user in active.items()))
    return active


def _calendar(event):
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//SIM-Orchard//EN\r\nBEGIN:VEVENT\r\n"
            f"UID:{event}\r\nDTSTAMP:20270110T010000Z\r\nDTSTART:20270110T030000Z\r\n"
            f"SUMMARY:{event}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n").encode("ascii")


def _mime(label, recipient=None):
    msg = EmailMessage(policy=SMTP)
    msg["From"], msg["Subject"] = "calendar@orchard.test", label
    msg["To"] = recipient or NEW
    if not recipient:
        msg["Cc"], msg["X-OwlMail-Run-ID"] = ORIGINAL, label
    msg.set_content("Agenda " + label)
    msg.add_alternative(f"<p>Agenda {label}</p>", subtype="html")
    msg.set_boundary(label + "-alternative")
    if recipient:
        msg.add_attachment(_calendar(label), maintype="text", subtype="calendar", filename=label + ".ics")
        msg.set_boundary(label + "-mixed")
    return msg.as_bytes()


def _inspect(raw, label, recipient=None):
    msg = BytesParser(policy=SMTP).parsebytes(raw)
    plain, html = msg.get_body(("plain",)), msg.get_body(("html",))
    _check(not any(part.defects for part in msg.walk()) and msg["Subject"] == label
           and msg.get_all("To") == [recipient or NEW] and msg.get_all("Cc", []) == ([] if recipient else [ORIGINAL])
           and plain is not None and html is not None and plain.get_content().rstrip() == "Agenda " + label
           and html.get_content().rstrip() == f"<p>Agenda {label}</p>")
    attachments = list(msg.iter_attachments())
    if not recipient:
        _check(not attachments and msg["X-OwlMail-Run-ID"] == label)
        return None
    _check(len(attachments) == 1 and attachments[0].get_content_type() == "text/calendar"
           and attachments[0].get_filename() == label + ".ics" and not msg["X-OwlMail-Run-ID"])
    payload = attachments[0].get_payload(decode=True)
    _check(payload == _calendar(label))
    return _digest(payload)


def _publish(db, prefix, phase, routes):
    events, receipts = [], []
    for group, members in GROUPS.items():
        key = f"{prefix}-{phase}-{group}"
        event = "SIM-Event-" + key
        db.executemany("INSERT INTO audience VALUES (?,?)", [(event, user) for user in members])
        deliveries = []
        for user in members:
            suffix = key + "-" + user[-1]
            address = ADDRESSES[user]
            _check(routes[address] == user)
            raw = _mime(event, address)
            delivery, copy = "SIM-Delivery-" + suffix, "SIM-Copy-" + suffix
            deliveries.append(delivery)
            db.execute("INSERT INTO ledger VALUES (?,?,?,?,?,'accepted',2,1)",
                       (delivery, event, user, _digest(raw), _digest(_calendar(event))))
            db.execute("INSERT INTO inbox(id,delivery,recipient,owner,raw) VALUES (?,?,?,?,?)",
                       (copy, delivery, address, routes[address] if phase == "post" else None, raw))
            row = db.execute("SELECT * FROM ledger JOIN inbox USING(delivery) WHERE delivery=?", (delivery,)).fetchone()
            _check(row and row["digest"] == _digest(row["raw"]) and row["subject"] == user
                   and row["recipient"] == address and row["ics"] == _inspect(row["raw"], event, address))
            receipts.append(dict(event_id=event, phase=phase, group=group, subject=user, recipient=address,
                                 mail_id="SIM-Mail-" + suffix, outbox_id="SIM-Outbox-" + suffix,
                                 task_id="SIM-Task-" + suffix, delivery_id=delivery, copy_id=row["id"],
                                 receipt_id="SIM-Receipt-" + suffix, state=row["state"], revision=row["revision"],
                                 attempt=row["attempt"], copy_sha256=row["digest"], ics_filename=event + ".ics",
                                 ics_sha256=row["ics"]))
        events.append(dict(event_id=event, phase=phase, group=group, publication_id="SIM-Publish-" + key,
                           audience=list(members), delivery_ids=deliveries))
    return events, receipts


def _control(db, prefix, routes):
    run = "SIM-Control-" + prefix
    raw, copies = _mime(run), []
    for user, addr in ADDRESSES.items():
        copy = run + "-" + user[-1]
        db.execute("INSERT INTO inbox(id,recipient,owner,raw,run) VALUES (?,?,?,?,?)",
                   (copy, addr, routes[addr], raw, run))
        copies.append(dict(copy_id=copy, subject=user, recipient=addr, copy_sha256=_digest(raw)))
    return dict(run_id=run, copies=copies)


def _login(db, policy, routes, proofs):
    # These synthetic windows begin in a fresh store after T02.2. They confer no earlier history.
    pending = db.execute("SELECT seq,recipient FROM inbox WHERE owner IS NULL").fetchall()
    _check(len(pending) == 4 and all(row["recipient"] in routes for row in pending))
    if policy == COMPARISON:
        _check(set(proofs) == set(routes))
        for row in pending:
            addr = row["recipient"]
            proof = proofs[addr]
            _check(proof["address"] == addr and proof["subject"] == routes[addr]
                   and proof["ref"] == "SIM-NewStore-" + routes[addr][-1]
                   and type(proof["start"]) is int and type(proof["end"]) is int
                   and proof["start"] <= row["seq"] <= 5 <= proof["end"])
        for address, user in routes.items():
            db.execute("UPDATE inbox SET owner=? WHERE recipient=?", (user, address))
    else:
        _check(policy == PRIMARY and not proofs)


def _counts(db, read=False):
    return {u: db.execute("SELECT COUNT(*) FROM inbox WHERE owner=? AND seen>=?", (u, int(read))).fetchone()[0]
            for u in (A, B)}


def _personal(db, user, ids, action):
    # Preflight the entire selection before returning bytes or applying any mutation.
    items = {}
    for key in dict.fromkeys(ids):
        row = db.execute("SELECT raw FROM inbox WHERE id=? AND owner=?", (key, user)).fetchone()
        if row is None:
            return 404, "missing"
        items[key] = row["raw"]
    if action == "read" or action == "delete":
        verb = "UPDATE inbox SET seen=1" if action == "read" else "DELETE FROM inbox"
        with db:
            db.executemany(verb + " WHERE id=? AND owner=?", [(key, user) for key in items])
        return 200, len(items)
    if action == "export":
        buf = BytesIO()
        with ZipFile(buf, "w", ZIP_DEFLATED) as archive:
            for key, raw in items.items():
                archive.writestr(key + ".eml", raw)
        return 200, buf.getvalue()
    _check(action == "raw" and len(items) == 1)
    return 200, next(iter(items.values()))


def _wait(db, user, cursor, run, recipient):
    if cursor[0] != user:
        return 400, []
    rows = db.execute("SELECT id FROM inbox WHERE owner=? AND seq>? AND run=? AND recipient=? ORDER BY seq",
                      (user, cursor[1], run, recipient))
    return 200, [row[0] for row in rows]


def _manifest(db):
    result = {}
    for row in db.execute("SELECT * FROM inbox LEFT JOIN ledger USING(delivery) ORDER BY id"):
        raw, address = row["raw"], row["recipient"]
        if row["run"]:
            ics = _inspect(raw, row["run"])
        else:
            ics = _inspect(raw, row["event"], address)
            _check(row["state"] == "accepted" and row["digest"] == _digest(raw) and ics == row["ics"]
                   and ADDRESSES[row["subject"]] == address and row["attempt"] == 1 and row["revision"] == 2)
        result[row["id"]] = dict(owner=row["owner"], recipient=address, copy_sha256=_digest(raw),
                                  ics_sha256=ics, read=bool(row["seen"]))
    return result


def _exercise(db, receipts, control, cursors, manifest):
    shared = {r["subject"]: r["copy_id"] for r in receipts if r["group"] == "AB" and r["phase"] == "post"}
    controls = {c["subject"]: c["copy_id"] for c in control["copies"]}
    run = control["run_id"]
    exports = {}
    for user, other in ((A, B), (B, A)):
        own = sorted(key for key, item in manifest.items() if item["owner"] == user)
        actual = [r[0] for r in db.execute("SELECT id FROM inbox WHERE owner=? ORDER BY id", (user,))]
        _check(actual == own and _wait(db, user, cursors[user], run, ADDRESSES[user]) == (200, [controls[user]]))
        _check(_personal(db, user, ["SIM-Absent"], "raw") == (404, "missing"))
        _check(_wait(db, user, cursors[other], run, ADDRESSES[user]) == (400, []))
        _check(_wait(db, user, cursors[user], run, ADDRESSES[other]) == (200, []))
        for key in manifest:
            status, value = _personal(db, user, [key], "raw")
            _check((status == 200 and _digest(value) == manifest[key]["copy_sha256"])
                   if key in own else (status, value) == (404, "missing"))
        status, payload = _personal(db, user, own, "export")
        with ZipFile(BytesIO(payload)) as archive:
            _check(status == 200 and archive.namelist() == [k + ".eml" for k in own])
            for key in own:
                _check(_personal(db, user, [key], "raw") == (200, archive.read(key + ".eml")))
            exports[user] = len(archive.namelist())
        for action in ("read", "delete", "export"):
            for key in (shared[other], "SIM-Absent"):
                _check(_personal(db, user, [shared[user], key], action) == (404, "missing"))
        _check(_manifest(db) == manifest)

    _check(_personal(db, A, [shared[A]] * 2, "read") == (200, 1))
    read = _counts(db, read=True)
    _check(read == {A: 1, B: 0} and _manifest(db)[shared[A]]["read"])
    _check(_personal(db, A, [shared[A]], "delete") == (200, 1))
    with db:
        _check(db.execute("DELETE FROM inbox WHERE owner=? AND run=?", (A, run)).rowcount == 1)
    _check(_personal(db, A, [shared[A]], "raw") == (404, "missing"))
    deleted = {shared[A], controls[A]}
    _check(_manifest(db) == {k: v for k, v in manifest.items() if k not in deleted})
    isolation = dict(foreign_status=404, missing_status=404, mixed_batch_status=404, foreign_cursor_status=400,
                     batch_unchanged=True, run_scoped=True, other_copy_unchanged=True, zip_matches=True)
    return read, deleted, isolation, exports


def _policy(path, policy, routes):
    comparison = policy == COMPARISON
    prefix = "V" if comparison else "E"
    proofs = {addr: dict(subject=user, address=addr, start=1, end=5, ref="SIM-NewStore-" + user[-1])
              for addr, user in routes.items()} if comparison else {}
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(SCHEMA)
        events, receipts = _publish(db, prefix, "pre", routes)
        _login(db, policy, routes, proofs)
        stages = dict(first_login=_counts(db))
        cursors = {u: (u, db.execute("SELECT MAX(seq) FROM inbox").fetchone()[0]) for u in (A, B)}
        post, sent = _publish(db, prefix, "post", routes)
        events.extend(post)
        receipts.extend(sent)
        stages["post_login"] = _counts(db)
        control = _control(db, prefix, routes)
        stages["with_control"] = _counts(db)
        db.commit()
        for user in (A, B):
            accessible = {r[0] for r in db.execute("SELECT event FROM audience WHERE subject=?", (user,))}
            _check(accessible == {e["event_id"] for e in events if e["group"] in (user[-1], "AB")})
        expected = {r["copy_id"]: dict(owner=None if r.get("phase") == "pre" and not comparison else r["subject"],
                                       recipient=r["recipient"], copy_sha256=r["copy_sha256"],
                                       ics_sha256=r.get("ics_sha256"), read=False)
                    for r in receipts + control["copies"]}
        _check(len(expected) == 10 and _manifest(db) == expected)
        stages["read"], deleted, isolation, exports = _exercise(db, receipts, control, cursors, expected)
        for r in receipts + control["copies"]:
            r["deleted"] = r["copy_id"] in deleted
        stages["final"] = _counts(db)
        n = 2 if comparison else 0
        _check(list(stages.values()) == [{A: n, B: n}, {A: n + 2, B: n + 2}, {A: n + 3, B: n + 3},
                                         {A: 1, B: 0}, {A: n + 1, B: n + 3}])

    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        manifest = _manifest(db)
        _check(manifest == {k: v for k, v in expected.items() if k not in deleted} and len(manifest) == 8)
        _check(_counts(db) == stages["final"] and db.execute("SELECT count(*) FROM ledger").fetchone()[0] == 8)
    return dict(policy=policy, comparison_only=comparison, continuity=list(proofs.values()), events=events,
                receipts=receipts, control=control, stages=stages, isolation=isolation, zip_entries=exports,
                manifest=manifest, retained=sum(m["owner"] is None for m in manifest.values()), reopened=True)


def run(data):
    """Never use a deployment inventory, mailbox, browser, or transport."""
    require_mock(data)
    routes = _routes(signoff.run())
    with TemporaryDirectory(prefix="owlmail-notifications-") as folder:
        policies = {p: _policy(Path(folder).resolve() / (p + ".sqlite"), p, routes) for p in (PRIMARY, COMPARISON)}
    receipts = [r for result in policies.values() for r in result["receipts"]]
    totals = dict(events=sum(len(p["events"]) for p in policies.values()), notifications=len(receipts),
                  ics=sum(bool(r["ics_sha256"]) for r in receipts), control_messages=len(policies),
                  control_copies=sum(len(p["control"]["copies"]) for p in policies.values()))
    _check(totals == dict(events=12, notifications=16, ics=16, control_messages=2, control_copies=4))
    _check(all(len({r[key] for r in receipts}) == 16 for key in ("copy_id", "delivery_id", "receipt_id")))
    return dict(task="T16.2", kind="mock", run_ref=data["common"]["run_ref"],
                environment_ref=data["common"]["environment_ref"], inventory_sha256=FIXTURE_SHA256,
                configured_policy=PRIMARY, comparison_only=COMPARISON, verified_routes=routes,
                live_delivery=False, target_tested=False, release_approved=False, public_gate="keep_closed",
                totals=totals, policies=policies)
