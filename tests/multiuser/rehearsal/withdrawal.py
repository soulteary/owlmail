"""T16.4. Freeze SIM-01 at committed native checkpoints and route only future work."""
from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import context19
import fault_ledger
import faults_mock as model
import signoff


CUTS = {"SIM-F05": "prepared", "SIM-F06": "worker_stopped",
        "SIM-F07": "data_reply_lost", "SIM-F10": "php_unavailable"}
FUTURE = "SIM-Future-Legacy"
# Batch 23 fields shared by offline and loopback. Platform evidence is checked by the caller.
COMMON = ("kind", "task", "run_ref", "inventory_sha256", "schedule", "cases", "unresolved_control",
          "recovery", "review", "target_tested", "pilot_approved", "release_approved", "public_gate")
COMMON_SHA256 = "cefc6822e6846c778c0a64cfd494c6ab949bcb09d450d8ffd31a42d8e991f954"


def _check(ok):
    if not ok:
        raise ValueError("Inconsistent SIM-01 withdrawal")


class _Routes:
    """Single-threaded producer and claim gate, separate from the four native ledgers."""

    def __init__(self, root):
        self.path = root / "routing.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.executescript("""
            CREATE TABLE gate(phase TEXT NOT NULL);
            INSERT INTO gate VALUES ('native');
            CREATE TABLE route(id TEXT PRIMARY KEY, owner TEXT NOT NULL, blocked INTEGER DEFAULT 0);
        """)

    def close(self):
        self.db.close()

    def snapshot(self):
        (phase,), = self.db.execute("SELECT phase FROM gate").fetchall()
        return phase, self.db.execute("SELECT * FROM route ORDER BY id").fetchall()

    def restart(self):
        before = self.snapshot()
        self.close()
        self.db = sqlite3.connect(self.path)
        _check(self.snapshot() == before)

    def publish(self, key):
        # Waking an existing ID never changes its consumer.
        with self.db:
            self.db.execute("""INSERT OR IGNORE INTO route(id,owner)
                               SELECT ?,phase FROM gate WHERE phase!='paused'""", (key,))
        return self.owner(key)

    def owner(self, key):
        row = self.db.execute("SELECT owner FROM route WHERE id=?", (key,)).fetchone()
        return row[0] if row else None

    def allows(self, key, consumer):
        return self.db.execute("""SELECT 1 FROM gate,route WHERE phase!='paused'
                                  AND id=? AND owner=? AND blocked=0""", (key, consumer)).fetchone() is not None

    def pause(self):
        with self.db:
            _check(self.db.execute("UPDATE gate SET phase='paused' WHERE phase='native'").rowcount == 1)

    def resume(self):
        with self.db:
            return self.db.execute("""UPDATE gate SET phase='legacy' WHERE phase='paused'
                                      AND NOT EXISTS(SELECT 1 FROM route WHERE blocked=1)""").rowcount == 1


class _Native(model._Case):
    """Use the original lease, attempt, recovery and projection operations on each side of the cut."""

    def __init__(self, root, routes, entry, settings):
        super().__init__(root, entry["case_id"], entry["name"], settings)
        self.routes = routes
        self.expected = entry

    def close(self):
        if self.db is not None:
            self.db.close()

    def prepare(self):
        _check(self.routes.publish(self.key) == "native" and not self.path.exists())
        super().prepare()

    def lease(self, second, worker, consumer="native"):
        return self.routes.allows(self.key, consumer) and super().lease(second, worker)

    def start(self, second, worker):
        return self.routes.allows(self.key, "native") and super().start(second, worker)

    def hold(self):
        self.prepare()
        if self.ref != "SIM-F05":
            _check(self.lease(0, model.PRIMARY) and self.start(0, model.PRIMARY))
            self.transport(0)
            if self.ref == "SIM-F10":
                self.open()
                self.mark(1, "reopened")
                self.mark(2, "php_unavailable")
        _check(self.timeline[-1]["event"] == CUTS[self.ref]
               and self.timeline == self.expected["timeline"][:len(self.timeline)])

    def restart(self):
        before = fault_ledger._snapshot(self.db)
        self.open()
        _check(fault_ledger._snapshot(self.db) == before and self.digest() == self.expected["snapshot_sha256"])
        _check(all(self.timeline[-1][k] == v for k, v in fault_ledger._position(self.db).items()))

    def drain(self):
        # Only F05 was still unattempted. Other cases must never reach transport again.
        lease = model.LEASE
        if self.ref == "SIM-F05":
            _check(self.lease(0, model.PRIMARY))
            self.open()
            _check(not self.lease(lease - 1, model.STANDBY))
            _check(self.lease(lease, model.STANDBY) and not self.start(lease, model.PRIMARY))
            _check(self.start(lease, model.STANDBY))
            self.transport(lease)
            self.open()
            self.mark(lease + 1, "reopened")
        elif self.ref in ("SIM-F06", "SIM-F07"):
            self.open()
            self.mark(1, "reopened")
        now = lease
        if self.ref in ("SIM-F06", "SIM-F10"):
            _check(self.lease(lease, model.STANDBY) and not self.start(lease, model.STANDBY))
            if self.ref == "SIM-F06":
                self.recover(model.STALE - 1)
                self.recover(model.STALE)
                now = model.STALE
        elif self.ref == "SIM-F07":
            _check(not self.start(1, model.PRIMARY))
            now = 0
        self.project(now + 2)
        self.open()
        self.project(now + 3, revision=0)
        self.recover(model.END)
        _check(not self.lease(model.END, model.STANDBY) and not self.start(model.END, model.STANDBY))
        if self.timeline[-1]["state"] == "unknown":
            self.review()
        self.restart()
        return self.verify(self.report())

    def verify(self, row):
        _check(row.pop("recipient") == model.ADDRESS)
        row.update(name=self.name, route="SIM-Route-A")
        if self.name == model.CONTROL:
            row["isolated"] = True
        _check(signoff._digest(row) == signoff._digest(self.expected))
        return row


def _main(root, stack, entries, settings, expected):
    routes = stack.enter_context(closing(_Routes(root)))
    cases = [stack.enter_context(closing(_Native(root, routes, entries[key], settings))) for key in CUTS]
    for case in cases:
        case.hold()
    routes.pause()
    checkpoints = {c.key: c.timeline[-1] for c in cases}
    inventory = {c.key: dict(owner=routes.owner(c.key), digest=c.digest(), state=checkpoints[c.key]["state"],
                             pending=checkpoints[c.key]["projection_pending"]) for c in cases}
    _check(signoff._digest(inventory) == signoff._digest(expected["inventory"])
           and expected["future"] == {FUTURE: "legacy"} and expected["live_switch"] is False)
    frozen = routes.snapshot()
    _check(routes.publish(FUTURE) is None)
    for c in cases:
        # Probe at the lease boundary so an unpaused claim could otherwise succeed.
        _check(not c.lease(model.LEASE, model.STANDBY) and not c.start(0, model.PRIMARY))
        c.restart()
        _check(not c.lease(model.LEASE, model.STANDBY))
    routes.restart()
    _check(routes.snapshot() == frozen and routes.publish(FUTURE) is None)
    pause = dict(publish_refused=True, claims_refused=len(cases), starts_refused=len(cases), restart_matches=True)

    _check(routes.resume() and routes.publish(FUTURE) == "legacy" and routes.allows(FUTURE, "legacy")
           and not routes.allows(FUTURE, "native"))
    resumed = routes.snapshot()
    routes.restart()
    _check(routes.publish(FUTURE) == "legacy")
    settled = {}
    for c in cases:
        _check(routes.publish(c.key) == "native" and not c.lease(model.LEASE, model.STANDBY, "legacy"))
        result = c.drain()
        settled[c.key] = dict(owner=routes.owner(c.key), state=result["state"], disposition=result["disposition"],
                              attempts=result["attempts"], copies=result["copies"])
    _check(routes.snapshot() == resumed and len(resumed[1]) == len(cases) + 1)
    pending = sum(fault_ledger._position(c.db)["projection_pending"] for c in cases)
    attempts, copies = (sum(row[k] - checkpoints[key][k] for key, row in settled.items())
                        for k in ("attempts", "copies"))
    _check(attempts == copies == 1 and pending == 0)
    resume = dict(future_only=True, duplicate_wakeups=len(cases) + 1, legacy_claims_refused=len(cases),
                  native_claims_on_future_refused=True, restart_matches=True, native_attempts_after_resume=attempts,
                  native_copies_after_resume=copies, pending_after_drain=pending)
    summary = dict(paused=True, inventory=inventory, settled=settled, future={FUTURE: routes.owner(FUTURE)},
                   migrated_existing=sum(row["owner"] != "native" for row in settled.values()),
                   live_switch=False, keep_native_consumer_and_ledger=True)
    return dict(withdrawal=summary, checkpoints=checkpoints, pause=pause, resume=resume)


def _control(entry, settings):
    # No route, sender ledger or receipt from the reconciled matrix survives into F13.
    with TemporaryDirectory(prefix="sim01-hold-") as folder, closing(_Routes(Path(folder))) as routes, \
            closing(_Native(Path(folder), routes, entry, settings)) as case:
        row = case.verify(case.exercise())
        _check(row["blocked"] and row["manual_review"]["action"] == "isolate_and_block")
        routes.pause()
        with routes.db:
            _check(routes.db.execute("UPDATE route SET blocked=1 WHERE id=?", (case.key,)).rowcount == 1)
        routes.restart()
        _check(not routes.resume() and routes.publish(FUTURE) is None and not routes.allows(case.key, "native"))
        return dict(delivery_id=case.key, isolated=True, blocked=row["blocked"], switched=False,
                    attempts=row["attempts"], copies=row["copies"])


def rehearse(faults, expected):
    """Compare the independently persisted pause and drain with the original SIM-01 withdrawal."""
    try:
        _check(signoff._digest({k: faults[k] for k in COMMON}) == COMMON_SHA256
               and faults["source"] in ("offline", "loopback"))
        settings = context19.load()["T16.0"]
        with TemporaryDirectory(prefix="sim01-withdraw-") as folder, ExitStack() as stack:
            result = _main(Path(folder), stack, faults["cases"], settings, expected)
        _check(signoff._digest(result["withdrawal"]) == signoff._digest(expected))
        result["control"] = _control(faults["unresolved_control"], settings)
        return result
    except (KeyError, TypeError, ValueError, sqlite3.Error, IndexError, RecursionError, AttributeError):
        raise ValueError("Invalid SIM-01 withdrawal evidence") from None
