"""T16.3 SIM-01. One disposable SQLite ledger per case, simulated seconds, no transport."""
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import delivery_mock
from rehearsal_common import FIXTURE_SHA256, require_mock


# Short, deterministic exercise parameters. No production timing is inferred.
LEASE, RETRY, STALE, END = 15, 30, 120, 180
PRIMARY, STANDBY = "SIM-Worker", "SIM-Standby"
OWNER, ADDRESS, TARGET = "SIM-B", "a@orchard.test", "SIM-Owl"
TERMINAL = {"accepted", "unknown", "failed", "cancelled"}
EXPECTED = {  # terminal state, attempts, observed copies, independent disposition
    "domain": ("failed", 1, 0, None),
    "tls": ("failed", 2, 0, None),
    "offline": ("failed", 2, 0, None),
    "safe_retry": ("accepted", 2, 1, None),
    "lease_takeover": ("accepted", 1, 1, None),
    "stale_submission": ("unknown", 1, 1, "confirmed_received"),
    "data_lost_received": ("unknown", 1, 1, "confirmed_received"),
    "data_lost_not_received": ("unknown", 1, 0, "confirmed_not_received"),
    "quit_failed": ("accepted", 1, 1, None),
    "writeback_interrupted": ("accepted", 1, 1, None),
    "authorization_changed": ("cancelled", 0, 0, None),
    "duplicate_wakeup": ("accepted", 1, 1, None),
}
CONTROL = "data_lost_unresolved"
SCHEMA = delivery_mock.SCHEMA + """
ALTER TABLE ledger ADD COLUMN snapshot_sha256 TEXT;
ALTER TABLE ledger ADD COLUMN retry_at INTEGER DEFAULT 0;
ALTER TABLE attempt ADD COLUMN started INTEGER;
ALTER TABLE attempt ADD COLUMN ended INTEGER;
ALTER TABLE attempt ADD COLUMN backend TEXT;
ALTER TABLE attempt ADD COLUMN signal TEXT;
CREATE TABLE receiver(delivery_id TEXT PRIMARY KEY REFERENCES ledger, evidence TEXT);
CREATE TABLE review(delivery_id TEXT PRIMARY KEY REFERENCES ledger, disposition TEXT,
                    operations_ref TEXT, business_ref TEXT, reviewed_at INTEGER);
"""


def _require(condition):
    if not condition:
        raise ValueError("Inconsistent SIM-01 fault evidence")


def _disposition(evidence, copies):
    # An empty inbox alone cannot establish nonacceptance.
    if evidence == "stored" and copies == 1:
        return "confirmed_received"
    if evidence == "rejected" and copies == 0:
        return "confirmed_not_received"
    return "unresolved"


def _permissions(role):
    return {"submit"} if role == "smtp_system" else {"personal_read"} if role == OWNER else set()


class _Case:
    """The model stores one immutable delivery and task in each independent database."""

    def __init__(self, root, ref, name, settings):
        self.path = root / (ref + ".sqlite")
        self.name, self.ref, self.timeline = name, ref, []
        self.key = ref + "-Delivery"
        self.address = "a@other.test" if name == "domain" else ADDRESS
        self.settings = settings
        self.target = settings["smtp_target_ref"]
        self.db = None

    def open(self):
        if self.db is not None:
            self.db.close()
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")

    def prepare(self):
        self.open()
        db = self.db
        db.executescript(SCHEMA)
        delivery_mock._preflight(db, self.settings)
        event = self.ref + "-Event"
        ics = delivery_mock.ICS.replace(b"SIM-Event-01", event.encode())
        with db:
            db.execute("INSERT INTO mail VALUES (?,?,?,?,?,?,0)",
                       (self.ref + "-Mail", event, "SIM-A", self.address, event.encode(), ics))
            db.execute("INSERT INTO outbox VALUES (?,?,1)", (self.ref + "-Outbox", self.ref + "-Mail"))
            db.execute("INSERT INTO task VALUES (?,?,?,NULL,0,0)",
                       (self.ref + "-Task", self.ref + "-Outbox", self.settings["queue_ref"]))
            db.execute("INSERT INTO ledger VALUES (?,?,'prepared',0,0,?,0)",
                       (self.key, self.ref + "-Task", self.digest()))
        self.mark(0, "prepared")

    def digest(self):
        event, sender, address, body, ics = self.db.execute("SELECT event_id,sender,recipient,body,ics FROM mail").fetchone()
        return sha256(b"\0".join([self.key.encode(), event.encode(), sender.encode(), address.encode(),
                                  self.target.encode(), body, ics])).hexdigest()

    def mark(self, second, event):
        row = self.db.execute("""SELECT state,revision,pending,php_revision,worker,expires,finished,
                              (SELECT count(*) FROM attempt),(SELECT count(*) FROM inbox)
                              FROM ledger,mail,task""").fetchone()
        state, rev, pending, php, worker, expires, archived, attempts, copies = row
        _require(not self.timeline or second >= self.timeline[-1]["second"])
        self.timeline.append(dict(second=second, event=event, state=state, revision=rev,
                                  projection_pending=bool(pending), projection_revision=php,
                                  worker=worker, lease_until=int(expires), archived=bool(archived),
                                  attempts=attempts, copies=copies))

    def lease(self, second, worker):
        with self.db:
            result = self.db.execute("UPDATE task SET worker=?,expires=? WHERE finished=0 AND expires<=?",
                                     (worker, second + LEASE, second))
        self.mark(second, "leased" if result.rowcount else "lease_refused")
        return result.rowcount == 1

    def start(self, second, worker):
        """Fence every attempt by lease, authorization, identity, state and retry time."""
        db = self.db
        with db:
            db.execute("BEGIN IMMEDIATE")
            state, due, digest = db.execute("SELECT state,retry_at,snapshot_sha256 FROM ledger").fetchone()
            _require(self.digest() == digest)
            leased = db.execute("SELECT 1 FROM task WHERE finished=0 AND worker=? AND expires>?",
                                (worker, second)).fetchone()
            if state not in ("prepared", "retry_wait") or second < due or not leased:
                self.mark(second, "submission_refused")
                return False
            if db.execute("SELECT silent,authorized FROM policy").fetchone() != (0, OWNER):
                db.execute("UPDATE ledger SET state='cancelled',revision=revision+1,pending=1")
                self.mark(second, "authorization_cancelled")
                return False
            _require(self.target == TARGET and "submit" in _permissions("smtp_system"))
            db.execute("UPDATE ledger SET state='submitting',revision=revision+1,retry_at=0")
            db.execute("INSERT INTO attempt(delivery_id,attempt,outcome,started,backend) "
                       "SELECT ?,count(*)+1,'submitting',?,? FROM attempt", (self.key, second, self.target))
        self.mark(second, "submitting")
        return True

    def finish(self, second, state, signal):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            edited = self.db.execute("UPDATE attempt SET outcome=?,ended=?,signal=? WHERE outcome='submitting'",
                                     (state, second, signal))
            changed = self.db.execute("UPDATE ledger SET state=?,revision=revision+1,pending=?,retry_at=? "
                                      "WHERE state='submitting'", (state, state in TERMINAL,
                                                                   second + RETRY if state == "retry_wait" else 0))
            _require(edited.rowcount == changed.rowcount == 1)
        self.mark(second, signal)

    def transport(self, second):
        """Record simulated receiver evidence independently before the sender sees a reply."""
        db = self.db
        active = db.execute("SELECT attempt FROM attempt WHERE outcome='submitting'").fetchone()
        _require(active is not None)
        attempt = active[0]
        if self.address != ADDRESS:
            return self.finish(second, "failed", "domain_rejected")
        if self.name in ("tls", "offline") or (self.name == "safe_retry" and attempt == 1):
            # The exercise caps confirmed nonacceptance at two attempts.
            return self.finish(second, "retry_wait" if attempt == 1 else "failed", self.name)
        if self.name != CONTROL:
            stored = self.name != "data_lost_not_received"
            with db:
                db.execute("INSERT INTO receiver VALUES (?,?)", (self.key, "stored" if stored else "rejected"))
                if stored:
                    db.execute("INSERT INTO inbox SELECT ?,?,?,?,body,ics FROM mail",
                               (self.ref + "-Copy", self.key, OWNER, self.target))
        if self.name == "stale_submission":
            self.mark(second, "worker_stopped")
        elif self.name.startswith("data_lost_"):
            self.finish(second, "unknown", "data_reply_lost")
        else:
            self.finish(second, "accepted", "quit_failed_after_250" if self.name == "quit_failed" else "data_250")

    def recover(self, second):
        stale = self.db.execute("SELECT 1 FROM attempt WHERE outcome='submitting' AND started<=?",
                                (second - STALE,)).fetchone()
        if stale:
            self.finish(second, "unknown", "stale_submission_isolated")
        else:
            self.mark(second, "recovery_noop")

    def project(self, second, revision=None):
        with self.db:
            state, latest = self.db.execute("SELECT state,revision FROM ledger").fetchone()
            _require(state in TERMINAL)
            applied = latest if revision is None else revision
            _require(0 <= applied <= latest)
            updated = self.db.execute("UPDATE mail SET php_revision=? WHERE php_revision<?", (applied, applied))
            if applied == latest:
                self.db.execute("UPDATE ledger SET pending=0 WHERE revision=?", (applied,))
                self.db.execute("UPDATE task SET finished=1")
        self.mark(second, "projected" if updated.rowcount else "projection_ignored")

    def exercise(self):
        self.prepare()
        _require(self.lease(0, PRIMARY))
        now, worker = 0, PRIMARY
        if self.name == "lease_takeover":
            self.open()
            _require(not self.lease(LEASE - 1, STANDBY) and self.lease(LEASE, STANDBY))
            _require(not self.start(LEASE, PRIMARY))
            now, worker = LEASE, STANDBY
        if self.name == "authorization_changed":
            with self.db:
                self.db.execute("UPDATE policy SET authorized='SIM-A'")
        if self.start(now, worker):
            self.transport(now)
        self.open()
        self.mark(now + 1, "reopened")
        if self.name in ("tls", "offline", "safe_retry"):
            _require(self.lease(RETRY - 1, STANDBY) and not self.start(RETRY - 1, STANDBY))
            _require(self.start(RETRY, STANDBY))
            self.transport(RETRY)
            now = RETRY
        elif self.name == "stale_submission":
            _require(self.lease(LEASE, STANDBY) and not self.start(LEASE, STANDBY))
            self.recover(STALE - 1)
            self.recover(STALE)
            now = STALE
        elif self.name.startswith("data_lost_"):
            _require(not self.start(1, PRIMARY))
        elif self.name == "writeback_interrupted":
            self.mark(2, "php_unavailable")
            self.open()
            _require(self.lease(LEASE, STANDBY) and not self.start(LEASE, STANDBY))
            now = LEASE
        # Even with an active replacement lease, a terminal ledger blocks another submission.
        if self.name == "duplicate_wakeup":
            _require(self.lease(LEASE, STANDBY) and not self.start(LEASE, STANDBY))
            now = LEASE
        self.project(now + 2)
        self.open()
        self.project(now + 3, revision=0)
        self.recover(END)
        _require(not self.lease(END, STANDBY) and not self.start(END, STANDBY))
        if self.timeline[-1]["state"] == "unknown":
            self.review()
        return self.report()

    def review(self):
        """Archive a separate simulated decision. Never edit or enqueue the original."""
        with self.db:
            evidence, copies = self.db.execute(
                "SELECT evidence,(SELECT count(*) FROM inbox) FROM ledger LEFT JOIN receiver USING(delivery_id) "
                "WHERE state='unknown' AND delivery_id=?", (self.key,)).fetchone()
            self.db.execute("INSERT INTO review VALUES (?,?,?,?,?)",
                            (self.key, _disposition(evidence, copies), self.settings["reconciliation_owner_ref"],
                             "SIM-Business", END))
        self.open()
        self.mark(END, "review_archived")

    def report(self):
        db = self.db
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM ledger JOIN task USING(task_id) JOIN outbox USING(outbox_id) "
                         "JOIN mail USING(mail_id)").fetchone()
        log = [dict(item) for item in db.execute("SELECT delivery_id,attempt,outcome,started,ended AS finished,"
                                                "backend AS target,signal FROM attempt ORDER BY attempt")]
        copies = db.execute("SELECT * FROM inbox").fetchall()
        external = sum(a["target"] != TARGET for a in log)
        resends = sum(prev["outcome"] != "retry_wait" or nxt["started"] < prev["finished"] + RETRY
                      for prev, nxt in zip(log, log[1:]))
        _require(row["delivery_id"] == self.key and row["snapshot_sha256"] == self.digest()
                 and row["finished"] == 1 and row["revision"] == row["php_revision"] and not row["pending"]
                 and row["revision"] == (len(log) * 2 or 1) and not external and not resends
                 and (not log or log[-1]["outcome"] == row["state"])
                 and all(a["delivery_id"] == self.key and a["attempt"] == i and a["finished"] is not None
                         for i, a in enumerate(log, 1)))
        _require(all(c["owner"] == OWNER and c["delivery_id"] == self.key and c["target"] == TARGET
                     and c["body"] == row["body"] and c["ics"] == row["ics"] for c in copies))
        receipt = db.execute("SELECT evidence FROM receiver WHERE delivery_id=?", (self.key,)).fetchone()
        evidence = receipt[0] if receipt else None
        review = db.execute("SELECT * FROM review WHERE delivery_id=?", (self.key,)).fetchone()
        disposition = review["disposition"] if review else None
        manual = None
        if review:
            _require(disposition == _disposition(evidence, len(copies)))
            action = {"confirmed_received": "no_resend", "confirmed_not_received": "separate_approval_new_linked_id",
                      "unresolved": "isolate_and_block"}[disposition]
            manual = dict(review, action=action, human_confirmed=False, resend_approved=False)
        alerts = [t["event"] for t in self.timeline if t["event"] in
                  {"stale_submission_isolated", "data_reply_lost", "php_unavailable", "quit_failed_after_250",
                   "authorization_cancelled", "domain_rejected", "tls", "offline", "safe_retry"}]
        outcome = row["state"], len(log), len(copies), disposition
        _require(outcome == (("unknown", 1, 0, "unresolved") if self.name == CONTROL else EXPECTED[self.name]))
        return dict(case_id=self.ref, delivery_id=self.key, task_id=row["task_id"], event_id=row["event_id"],
                    mail_id=row["mail_id"], outbox_id=row["outbox_id"], snapshot_sha256=row["snapshot_sha256"],
                    recipient=self.address, recipient_owner=OWNER if self.address == ADDRESS else None, state=row["state"],
                    revision=row["revision"], attempts=len(log), attempt_log=log, copies=len(copies),
                    copy_ids=[c["copy_id"] for c in copies], projection_revision=row["php_revision"],
                    projection_pending=bool(row["pending"]), archived=bool(row["finished"]),
                    external_deliveries=external, timeline=self.timeline, receiver_evidence=evidence,
                    alerts=alerts, manual_review=manual, disposition=disposition, blocked=disposition == "unresolved",
                    unexpected_resends=resends)


def run(data):
    require_mock(data)
    settings = data["T16.0"]
    cases = {}
    with TemporaryDirectory(prefix="orchard-faults-") as scratch:
        for index, name in enumerate([*EXPECTED, CONTROL], 1):
            test = _Case(Path(scratch), f"SIM-F{index:02}", name, settings)
            try:
                cases[name] = test.exercise()
            finally:
                if test.db is not None:
                    test.db.close()
    control = cases.pop(CONTROL)
    control["isolated"] = True
    return dict(kind="mock", task="T16.3", run_ref=data["common"]["run_ref"], inventory_sha256=FIXTURE_SHA256,
                target_tested=False, release_approved=False, public_gate="keep_closed", live_delivery=False,
                clock="simulated", lease_seconds=LEASE, retry_seconds=RETRY, stale_seconds=STALE,
                observation_seconds=END, max_attempts=2, reconciliation_owner_ref=settings["reconciliation_owner_ref"],
                system_account_read_status=200 if "personal_read" in _permissions("smtp_system") else 401,
                external_deliveries=sum(row["external_deliveries"] for row in cases.values()),
                unreconciled=[name for name, row in cases.items() if row["blocked"]],
                cases=cases, unresolved_control=control)
