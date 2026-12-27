"""T16.3. Observe the fixed SIM-01 scheduler at committed SQLite boundaries."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import context19
import delivery_mock
import faults_mock as model
from rehearsal_common import require_mock
import signoff


# Parsed T16.3 from the archived dispatch, including the independent control.
MODEL_SHA256 = "0e9cccd1e4234913542c20bef361b8f74cabcbcd09ad0c363139812a2115b28b"
TABLES = ("mail", "outbox", "task", "ledger", "attempt", "inbox", "policy", "receiver", "review")
FIELDS = ("state", "revision", "attempts", "copies", "projection_revision", "projection_pending", "archived")


def _check(condition):
    if not condition:
        raise ValueError("Inconsistent SIM-01 fault ledger")


def _snapshot(db):
    _check(not db.in_transaction)
    return {table: [tuple(r) for r in db.execute("SELECT * FROM " + table + " ORDER BY rowid")]
            for table in TABLES}


def _position(db):
    rows = db.execute("""
        SELECT state, revision, (SELECT count(*) FROM attempt), (SELECT count(*) FROM inbox),
               php_revision, pending, finished
          FROM ledger JOIN task USING(task_id) JOIN outbox USING(outbox_id) JOIN mail USING(mail_id)
    """).fetchall()
    _check(len(rows) == 1 and all(v in (0, 1) for v in rows[0][-2:]))
    return dict(zip(FIELDS, (*rows[0][:-2], bool(rows[0][-2]), bool(rows[0][-1]))))


class _Observed(model._Case):
    def __init__(self, root, name, settings, baseline, submit):
        super().__init__(root, baseline["case_id"], name, settings)
        self.expected = baseline
        self.submit = submit
        self.handoffs = []
        self.reopens = []
        self.ignored = False
        _check(not self.path.exists())

    def open(self):
        if self.db is None:
            return super().open()
        before = _snapshot(self.db)
        super().open()
        _check(_snapshot(self.db) == before)
        current = _position(self.db)
        last = self.timeline[-1]
        _check(all(current[field] == last[field] for field in FIELDS))
        self.reopens.append(dict(after=last["event"], **current))

    def transport(self, second):
        # A separate reader must see a committed attempt, still in its original
        # lease, before the caller may observe or deliver even a simulated copy.
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("""
                SELECT delivery_id, attempt, worker, expires, event_id, recipient, body, ics, snapshot_sha256
                  FROM ledger JOIN task USING(task_id) JOIN outbox USING(outbox_id) JOIN mail USING(mail_id)
                  JOIN attempt USING(delivery_id) CROSS JOIN policy
                 WHERE state='submitting' AND outcome='submitting' AND started=? AND ended IS NULL
                   AND queue=? AND backend=? AND expires>? AND finished=0 AND relayed=1
                   AND retry_at=0 AND pending=0 AND php_revision=0 AND revision=2*attempt-1
                   AND silent=0 AND authorized=? AND sender='SIM-A'
            """, (second, self.settings["queue_ref"], self.target, second, model.OWNER)).fetchall()
            _check(len(rows) == 1)
            key, number, worker, expires, event, recipient, body, ics, digest = rows[0]
            history = db.execute("SELECT outcome,ended FROM attempt WHERE attempt<? ORDER BY attempt",
                                 (number,)).fetchall()
        attempts = [step for step in self.expected["timeline"] if step["event"] == "submitting"]
        _check(key == self.key and number == len(self.handoffs) + 1 <= len(attempts)
               and recipient == self.expected["recipient"] and digest == self.expected["snapshot_sha256"]
               and event == self.expected["event_id"] and body == event.encode()
               and ics == delivery_mock.ICS.replace(b"SIM-Event-01", body))
        step = attempts[number - 1]
        _check((worker, second, expires) == (step["worker"], step["second"], step["lease_until"])
               and len(history) == number - 1 and all(state == "retry_wait" and end + model.RETRY <= second
                                                     for state, end in history))
        self.handoffs.append(dict(attempt=number, worker=worker, started=second, lease_until=int(expires),
                                  body_sha256=sha256(body).hexdigest(), ics_sha256=sha256(ics).hexdigest()))
        _check(self.submit(self.ref, number, key, body, ics) is None)
        super().transport(second)

    def project(self, second, revision=None):
        before = _snapshot(self.db)
        super().project(second, revision)
        after = _snapshot(self.db)
        if revision is not None:
            _check(revision == 0 and before == after)
            self.ignored = True
        pos = _position(self.db)
        _check(pos["projection_revision"] == pos["revision"] and not pos["projection_pending"]
               and pos["archived"] and before["attempt"] == after["attempt"]
               and before["inbox"] == after["inbox"])

    def verify(self):
        report = self.exercise()
        control = self.name == model.CONTROL
        if control:
            report["isolated"] = True
        _check(signoff._digest(report) == signoff._digest(self.expected))
        saved = _snapshot(self.db)
        self.db.close()
        self.db = None
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as db:
            delivery_mock._preflight(db, self.settings)
            _check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                   and not db.execute("PRAGMA foreign_key_check").fetchall() and saved == _snapshot(db))
            final = _position(db)
        _check(len(self.reopens) >= 2 and self.ignored and len(self.handoffs) == final["attempts"]
               and all(final[k] == report[k] for k in FIELDS))
        return report, dict(delivery_id=self.key, **final, handoffs=self.handoffs, reopens=self.reopens,
                            timeline_sha256=signoff._digest(report["timeline"]), old_projection_ignored=self.ignored,
                            closed_store_verified=True, isolated_control=control)


def exercise(data, submit):
    """Return the original private model shape and the redacted reopen evidence."""
    require_mock(data)
    raw = model.run(data)
    _check(signoff._digest(raw) == MODEL_SHA256 and callable(submit))
    recovery = {}
    for name in [*model.EXPECTED, model.CONTROL]:
        group, key = (raw, "unresolved_control") if name == model.CONTROL else (raw["cases"], name)
        # Remove each private database before creating the next one. The blocked
        # F13 control has no access to the twelve earlier ledgers or inboxes.
        with TemporaryDirectory(prefix="sim01-fault-") as folder:
            case = _Observed(Path(folder).resolve(), name, data["T16.0"].copy(), group[key], submit)
            try:
                group[key], recovery[case.ref] = case.verify()
            finally:
                if case.db is not None:
                    case.db.close()
    _check(len(recovery) == 13 and signoff._digest(raw) == MODEL_SHA256)
    return raw, recovery
