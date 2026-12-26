"""SIM-01 route decisions. The caller closes both stores and copies the directory."""
from hashlib import sha256
import json
import re
import sqlite3

from history_mock import A, B, ORIGINAL, OTHER, NEW

IDS = {ORIGINAL: "SIM-Route-A", OTHER: "SIM-Route-B", NEW: "SIM-Route-A2"}
NAMESPACE = "SIM-Team"
SCHEMA = """
CREATE TABLE route(address TEXT PRIMARY KEY, id TEXT UNIQUE NOT NULL, revision INTEGER NOT NULL,
                   state TEXT NOT NULL, owner TEXT, CHECK (revision > 0),
                   CHECK ((state='pending' AND owner IS NULL) OR
                          (state IN ('bound','blocked') AND owner IS NOT NULL)));
CREATE TABLE audit(seq INTEGER PRIMARY KEY, route_id TEXT NOT NULL REFERENCES route(id),
                   revision INTEGER NOT NULL, checkpoint_sha256 TEXT NOT NULL,
                   evidence TEXT NOT NULL, UNIQUE(route_id,revision));
PRAGMA user_version=1;
"""


class Blocked(ValueError):
    """The address cannot currently receive mail."""


class StaleRecipient(ValueError):
    """An earlier recipient selection no longer matches the active route."""


def _digest(plan):
    return sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


class Routes:
    """A single fixed namespace, with synthetic mailbox identities supplied by History."""

    def __init__(self, root, create=True):
        path = root / "routes.sqlite"
        if create == path.exists():
            raise ValueError("Expected a new or existing SIM-01 route store as requested")
        self.db = sqlite3.connect(path)
        self.backup_ref = None
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            if create:
                self.db.executescript(SCHEMA)
            if self.db.execute("PRAGMA user_version").fetchone() != (1,):
                raise ValueError("Unexpected SIM-01 route schema")
        except Exception:
            self.close()
            raise

    def close(self):
        self.db.close()

    def snapshot(self):
        return {addr: dict(id=rid, revision=rev, state=state, owner=owner)
                for addr, rid, rev, state, owner in self.db.execute(
                    "SELECT address,id,revision,state,owner FROM route ORDER BY address")}

    def audit(self):
        return [json.loads(row[0]) for row in self.db.execute("SELECT evidence FROM audit ORDER BY seq")]

    def _online(self, address):
        if self.backup_ref is not None or address not in IDS:
            raise ValueError("Offline or unknown SIM-01 route")

    def accept(self, address, expected=None):
        """Compare an earlier RCPT snapshot to the current route before accepting DATA."""
        self._online(address)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = self.snapshot().get(address)
            if current and current["state"] == "blocked":
                raise Blocked("SIM-01 route blocked")
            if expected is not None and current != expected:
                raise StaleRecipient("Stale SIM-01 recipient snapshot")
            if current is None:
                self.db.execute("INSERT INTO route VALUES (?,?,1,'pending',NULL)", (address, IDS[address]))
                return None
            return current["owner"]

    def bind(self, address, subject):
        """The caller has verified the current address. Never infer a transfer."""
        self._online(address)
        if subject not in (A, B):
            raise ValueError("Unknown SIM-01 identity")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.snapshot().get(address)
            if not row:
                self.db.execute("INSERT INTO route VALUES (?,?,1,'bound',?)", (address, IDS[address], subject))
            elif row["state"] == "pending":
                self.db.execute("UPDATE route SET owner=?,state='bound',revision=revision+1 WHERE address=?",
                                (subject, address))
            elif row["state"] == "blocked" or row["owner"] != subject:
                return "conflict"
            return "bound"

    def freeze(self, backup_ref, subjects, *, checkpoint_sha256, namespace=NAMESPACE,
               pending=(), outcome_known=True):
        """Record the caller's offline checkpoint. A new session must reopen the DB."""
        if self.backup_ref is not None or backup_ref not in ("SIM-Backup-1", "SIM-Backup-2"):
            raise ValueError("Expected a fresh offline checkpoint")
        if (not isinstance(checkpoint_sha256, str) or not re.fullmatch("[0-9a-f]{64}", checkpoint_sha256)
                or checkpoint_sha256 == "0" * 64):
            raise ValueError("Expected a checkpoint SHA-256")
        self.backup_ref = backup_ref
        self.checkpoint_sha256 = checkpoint_sha256
        self.subjects = frozenset(subjects) if namespace == NAMESPACE else frozenset()
        self.pending = frozenset(pending)
        self.outcome_known = outcome_known

    def _block_evidence(self, route, address):
        entry = self.db.execute("SELECT evidence,checkpoint_sha256 FROM audit WHERE route_id=? AND revision=?",
                                (route["id"], route["revision"])).fetchone()
        if entry is None:
            raise ValueError("Missing operator block audit")
        evidence, prior = json.loads(entry[0]), entry[1]
        if (not isinstance(evidence, dict) or evidence.get("action") != "block"
                or evidence.get("address") != address or evidence.get("route_id") != route["id"]
                or evidence.get("revision") != route["revision"] or evidence.get("state") != "blocked"
                or evidence.get("owner") != route["owner"] or evidence.get("target") != route["owner"]
                or evidence.get("namespace") != NAMESPACE or evidence.get("backup_ref") != "SIM-Backup-1"
                or evidence.get("checkpoint_sha256") != prior or prior == self.checkpoint_sha256
                or evidence.pop("audit_id", None) != f'{route["id"]}-Audit-{route["revision"]}-{prior[:12]}'):
            raise ValueError("Mismatched operator block audit")
        digest = evidence.pop("confirmation", None)
        if digest != _digest(dict(evidence, revision=route["revision"] - 1, state="bound")):
            raise ValueError("Invalid operator block confirmation")

    def plan(self, action, address, target=None, verified=False):
        """Inspect only. The confirmation is local to this model, never a CLI token."""
        if not self.backup_ref or self.outcome_known is not True:
            raise ValueError("Offline backup and a known previous outcome required")
        current = self.snapshot().get(address)
        if not current or current["id"] != IDS.get(address) or not current["owner"]:
            raise ValueError("Existing personal route required")
        owner = current["owner"]
        if action == "block":
            if self.backup_ref != "SIM-Backup-1" or current["state"] != "bound" or target is not None:
                raise ValueError("Block requires a bound route at checkpoint one")
            target, reason = owner, "SIM-01 address rotation"
        elif action == "reassign":
            if (self.backup_ref != "SIM-Backup-2" or current["state"] != "blocked"
                    or verified is not True or (address, owner, target) != (ORIGINAL, A, B)):
                raise ValueError("Expected verified SIM-01 transfer at checkpoint two")
            self._block_evidence(current, address)
            reason = "SIM-01 new holder verified"
        else:
            raise ValueError("Unknown operator action")
        if not {owner, target} <= self.subjects or self.pending.intersection({owner, target}):
            raise ValueError("Existing same-namespace boxes and completed recovery required")
        plan = dict(action=action, namespace=NAMESPACE, address=address, route_id=current["id"],
                    revision=current["revision"], state=current["state"], owner=owner, target=target,
                    verified=verified, reason=reason, backup_ref=self.backup_ref,
                    checkpoint_sha256=self.checkpoint_sha256)
        return dict(plan, confirmation=_digest(plan))

    def apply(self, plan, confirmation):
        """Recompute the exact plan under the same write transaction as its audit."""
        if (not isinstance(plan, dict) or not confirmation or confirmation != plan.get("confirmation")
                or confirmation != _digest({key: value for key, value in plan.items() if key != "confirmation"})):
            raise ValueError("Missing or incorrect confirmation")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            action, address = plan["action"], plan["address"]
            target = plan["target"] if action == "reassign" else None
            actual = self.plan(action, address, target, plan["verified"])
            if actual != plan:
                raise ValueError("Stale route plan")
            state = "blocked" if action == "block" else "bound"
            rev = actual["revision"] + 1
            change = self.db.execute("UPDATE route SET state=?,owner=?,revision=? "
                                     "WHERE id=? AND revision=? AND owner=? AND state=?",
                                     (state, actual["target"], rev, actual["route_id"],
                                      actual["revision"], actual["owner"], actual["state"]))
            if change.rowcount != 1:
                raise ValueError("Route changed")
            audit_id = f'{actual["route_id"]}-Audit-{rev}-{self.checkpoint_sha256[:12]}'
            audit = dict(actual, revision=rev, state=state, audit_id=audit_id)
            self.db.execute("INSERT INTO audit(route_id,revision,checkpoint_sha256,evidence) VALUES (?,?,?,?)",
                            (actual["route_id"], rev, self.checkpoint_sha256, json.dumps(audit, sort_keys=True)))
            return audit
