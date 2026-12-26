"""SIM-01 mail storage only. The caller controls routing and conflict decisions."""
from hashlib import sha256
import sqlite3


A, B = "SIM-A", "SIM-B"
ORIGINAL, OTHER, NEW = "a@orchard.test", "b@orchard.test", "a2@orchard.test"
COPIES = {
    "SIM-Past-A": ORIGINAL, "SIM-Past-B": OTHER, "SIM-Past-A2": NEW,
    "SIM-Copy-A-01": ORIGINAL, "SIM-Copy-B-01": OTHER,
    "SIM-Copy-A-02": NEW, "SIM-Copy-B-02": ORIGINAL,
}
# Fictional evidence for the pending periods alone. No subsequent holder inherits it.
WINDOWS = {ORIGINAL: (A, "SIM-Proof-A"), OTHER: (B, "SIM-Proof-B"), NEW: (A, "SIM-Proof-A2")}
SCHEMA = """
CREATE TABLE settings(policy TEXT NOT NULL);
CREATE TABLE box(id INTEGER PRIMARY KEY, owner TEXT UNIQUE, pending TEXT UNIQUE,
                 retained INTEGER DEFAULT 0, CHECK ((owner IS NULL) != (pending IS NULL)));
CREATE TABLE mail(copy_id TEXT PRIMARY KEY, address TEXT NOT NULL, received INTEGER NOT NULL,
                  box_id INTEGER NOT NULL REFERENCES box, body BLOB NOT NULL);
"""


def _body(copy_id):
    return ("Mock content for " + copy_id).encode("ascii")


def _require_window(proof, subject, address, first, last, tick):
    if (not isinstance(proof, dict) or set(proof) != {"ref", "subject", "address", "start", "end"}
            or (subject, proof["ref"]) != WINDOWS[address]
            or proof["subject"] != subject or proof["address"] != address
            or type(proof["start"]) is not int or type(proof["end"]) is not int
            or not proof["start"] <= first <= last <= tick <= proof["end"]):
        raise ValueError("Missing continuous SIM-01 ownership evidence")


class History:
    """One temporary SQLite file per policy. Its BLOBs and ownership move atomically."""

    def __init__(self, root, policy, create=True):
        path = root / "history.sqlite"
        if policy not in ("explicit-history", "verified-email") or create == path.exists():
            raise ValueError("Expected a new or existing SIM-01 history as requested")
        self.db = sqlite3.connect(path)
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            if create:
                self.db.executescript(SCHEMA)
                with self.db:
                    self.db.execute("INSERT INTO settings VALUES (?)", (policy,))
            if self.db.execute("SELECT policy FROM settings").fetchall() != [(policy,)]:
                raise ValueError("SIM-01 history policy changed")
            self.policy = policy
        except Exception:
            self.close()
            raise

    def close(self):
        self.db.close()

    def subjects(self):
        return {row[0] for row in self.db.execute("SELECT owner FROM box WHERE owner IS NOT NULL")}

    def received(self):
        return dict(self.db.execute("SELECT copy_id, received FROM mail ORDER BY copy_id"))

    def deliver(self, copy_id, address, owner, tick):
        if (copy_id not in COPIES or COPIES[copy_id] != address or type(tick) is not int
                or (owner is not None and owner not in self.subjects())):
            raise ValueError("Invalid SIM-01 delivery")
        with self.db:
            if owner is None:
                self.db.execute("INSERT OR IGNORE INTO box(pending) VALUES (?)", (address,))
                row = self.db.execute("SELECT id FROM box WHERE pending=? AND retained=0", (address,)).fetchone()
            else:
                row = self.db.execute("SELECT id FROM box WHERE owner=?", (owner,)).fetchone()
            if not row or self.db.execute("SELECT 1 FROM mail WHERE copy_id=?", (copy_id,)).fetchone():
                raise ValueError("Retained destination or duplicate SIM-01 copy")
            self.db.execute("INSERT INTO mail VALUES (?,?,?,?,?)", (copy_id, address, tick, row[0], _body(copy_id)))

    def login(self, subject, address, verified, tick, proof=None):
        if (subject not in (A, B) or address not in WINDOWS
                or type(verified) is not bool or type(tick) is not int):
            raise ValueError("Invalid SIM-01 login")
        with self.db:
            if not verified:
                self.db.execute("INSERT OR IGNORE INTO box(owner) VALUES (?)", (subject,))
                return "verification_required"
            pending = self.db.execute(
                "SELECT id, MIN(received), MAX(received) FROM box JOIN mail ON id=box_id "
                "WHERE pending=? AND retained=0 GROUP BY id", (address,)).fetchone()
            if not pending or self.policy == "explicit-history":
                self.db.execute("INSERT OR IGNORE INTO box(owner) VALUES (?)", (subject,))
                if not pending:
                    return "none"
                self.db.execute("UPDATE box SET retained=1 WHERE id=?", (pending[0],))
                return "retained"

            source, first, last = pending
            _require_window(proof, subject, address, first, last, tick)
            personal = self.db.execute("SELECT id FROM box WHERE owner=?", (subject,)).fetchone()
            if not personal:
                self.db.execute("UPDATE box SET owner=?, pending=NULL WHERE id=?", (subject, source))
                return "direct"
            self.db.execute("UPDATE mail SET box_id=? WHERE box_id=?", (personal[0], source))
            self.db.execute("DELETE FROM box WHERE id=?", (source,))
            return "merged"

    def snapshot(self):
        copies = {}
        for key, address, owner, pending, body in self.db.execute(
                "SELECT copy_id,address,owner,pending,body FROM mail LEFT JOIN box ON box_id=id ORDER BY copy_id"):
            if (COPIES.get(key) != address or body != _body(key)
                    or (owner is None and pending != address)):
                raise ValueError("SIM-01 copy or body changed")
            copies[key] = dict(address=address, owner=owner, sha256=sha256(body).hexdigest())
        return copies

    def unowned(self):
        result = {"pending": [], "isolated": []}
        for key, retained in self.db.execute(
                "SELECT copy_id,retained FROM mail JOIN box ON box_id=id WHERE owner IS NULL ORDER BY copy_id"):
            result["isolated" if retained else "pending"].append(key)
        return result

    def visible(self, subject):
        rows = self.db.execute("SELECT copy_id FROM mail JOIN box ON box_id=id WHERE owner=? ORDER BY copy_id",
                               (subject,))
        return [row[0] for row in rows]

    def read(self, subject, copy_id):
        return 200 if copy_id in self.visible(subject) else 404
