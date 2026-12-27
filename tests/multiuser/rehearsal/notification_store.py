"""T16.2. Match the fresh store to the eight E notifications and two control copies."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import context19
from calendar_delivery import MODEL_SHA256 as BASELINE
import check
from history_mock import A, B
import lab
from lab import require
import notifications_mock as model
from rehearsal_common import require_mock
import signoff


POLICY = "explicit-history"
ROUTES = {A: "SIM-Route-A2", B: "SIM-Route-A"}
ADDRESSES = {A: "a2" + lab.DOMAIN, B: "a" + lab.DOMAIN}
SENDER = "calendar" + lab.DOMAIN
STAGES = ("pending", "first_login", "post", "control", "read", "deleted", "final")
SHARED = "SIM-Copy-E-post-AB-A"
CONTROL = "SIM-Control-E-A"


def reference(data):
    """Replay only the reviewed policy from the archived dispatch, in a new database."""
    require_mock(data)
    with TemporaryDirectory(prefix="sim01-e-") as tmp:
        ref = model._policy(Path(tmp).resolve() / "business.sqlite", POLICY,
                            model._routes(signoff.run()))
    require(signoff._digest(ref) == BASELINE, "Recheck the archived E sample")
    return ref


def _count(owners):
    counts = Counter(owners)
    return {user: counts[user] for user in (A, B)}


def summary(rows):
    owners = [row["owner"] for row in rows.values()]
    return dict(visible=_count(owners), read=_count(row["owner"] for row in rows.values() if row["read"]),
                isolated=owners.count("isolated"), pending=owners.count("pending"), copies=len(rows),
                calendars=sum(bool(row["ics_sha256"]) for row in rows.values()))


def expected(ref, stage):
    """Associate each copy with the receiving mailbox at this observation point."""
    require(stage in STAGES, "Unknown notification stage")
    rows = {}
    for item in ref["receipts"] + ref["control"]["copies"]:
        label, phase, subject = item["copy_id"], item.get("phase"), item["subject"]
        if stage in ("pending", "first_login") and phase != "pre":
            continue
        if not phase and stage == "post":
            continue
        if (stage in ("deleted", "final") and label == SHARED) or (stage == "final" and label == CONTROL):
            continue
        owner = subject
        if phase == "pre":
            owner = "pending" if stage == "pending" else "isolated"
        rows[label] = dict(owner=owner, route=ROUTES[subject], read=stage == "read" and label == SHARED,
                           copy_sha256=item["copy_sha256"], ics_sha256=item.get("ics_sha256"))
    return rows


def _boxes(root, pending, stopped):
    path = root / "control/control.sqlite"
    require(stopped == (not (root / "listeners.json").exists()), "Unexpected notification process state")
    if stopped:
        require(not any(path.with_name(path.name + ext).exists() for ext in ("-wal", "-shm", "-journal")),
                "Unsettled notification database")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro" + ("&immutable=1" if stopped else ""), uri=True)) as db:
        db.execute("BEGIN")
        if stopped:
            require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                    and not db.execute("PRAGMA foreign_key_check").fetchall(), "Notification database integrity")
        routes = db.execute("SELECT namespace,address,state,revision,mailbox_id FROM recipient_route").fetchall()
        boxes = db.execute("""
            SELECT m.id,m.state,i.subject FROM mailbox m
            LEFT JOIN identity i ON m.owner_identity_id=i.id AND i.personal_mailbox_id=m.id AND i.namespace='main'
            WHERE m.merged_into_id IS NULL AND m.retired_at IS NULL
        """).fetchall()
        audit = db.execute("""
            SELECT r.address,a.source_id FROM binding_audit a JOIN recipient_route r ON r.id=a.route_id
            JOIN identity i ON i.id=a.identity_id AND i.personal_mailbox_id=a.target_id AND i.namespace=r.namespace
            WHERE a.evidence='trusted_login' AND a.revision=2 AND a.target_id=r.mailbox_id
        """).fetchall()
        require(db.execute("SELECT count(*) FROM mailbox").fetchone() == (len(boxes),)
                and db.execute("SELECT count(*) FROM identity").fetchone() == (0 if pending else 2,)
                and db.execute("SELECT count(*) FROM binding_audit").fetchone() == (len(audit),)
                and db.execute("SELECT count(*) FROM merge_journal").fetchone() == (0,),
                "Unexpected notification mailbox population")
    require(len(routes) == 2 and {r[1] for r in routes} == set(ADDRESSES.values())
            and all(ns == "main" and (state, rev) == (("pending", 1) if pending else ("bound", 2))
                    for ns, _, state, rev, _ in routes), "Not the two fresh notification routes")
    current = {address: key for _, address, _, _, key in routes}
    retained = current if pending else dict(audit)
    require(len(audit) == (0 if pending else 2) and set(retained) == set(current), "Wrong login history")
    wanted = [(key, "pending", None) for key in retained.values()]
    if not pending:
        wanted += [(current[address], "personal", "local-" + user[-1].lower()) for user, address in ADDRESSES.items()]
    require(len(boxes) == len(wanted) and set(boxes) == set(wanted)
            and len({x[0] for x in wanted}) == len(wanted), "Mailbox binding changed")
    return current, retained


def _calendar(mail, key, meta, row):
    files = meta.get("attachments", [])
    folder = mail / key
    if "event_id" not in row:
        require(not files and not list(folder.iterdir()), "Unexpected control attachment")
        return None
    require(len(files) == 1, "Expected one calendar")
    item = files[0]
    name = item["generatedFileName"]
    require(Path(name).name == name and name.endswith(".ics") and item["storage"] == "local"
            and [p.name for p in folder.iterdir()] == [name], "Unexpected calendar storage")
    content = (folder / name).read_bytes()
    digest = sha256(content).hexdigest()
    require(content == model._calendar(row["event_id"]) and item["size"] == len(content)
            and digest == item["contentSha256"] == row["ics_sha256"], "Calendar file changed")
    return digest


class Store:
    """Keep native identifiers private. Match identical To/Cc bytes by actual envelope."""
    def __init__(self, ref):
        self.ref = ref
        items = ref["receipts"] + ref["control"]["copies"]
        self.keys = {(row["copy_sha256"], ADDRESSES[row["subject"]]): row for row in items}
        require(len(self.keys) == 10, "Ambiguous notification labels")
        self.stages = {}
        self.ids = {}
        self._private = {}
        self.transactions = 0

    def scan(self, root, stage, raw_by_label, *, stopped=False):
        index = len(self.stages)
        require((index == len(STAGES) and stage == "final") or (index < len(STAGES) and STAGES[index] == stage),
                "Missing notification observation")
        current, retained = _boxes(root, stage == "pending", stopped)
        planned = expected(self.ref, stage)
        mail = root / "mail"
        metadata = mail / ".owlmail-meta"
        native = {p.stem for p in mail.glob("*.eml")}
        require(len(native) == len(planned) and native == {p.stem for p in metadata.glob("*.json")},
                "Unexpected notification inventory")
        observed, transactions = {}, {}
        for key in native:
            raw = (mail / (key + ".eml")).read_bytes()
            digest = sha256(raw).hexdigest()
            meta = check.read(metadata / (key + ".json"))
            own, env = meta["ownership"], meta["envelope"]
            require(meta["id"] == key and meta["version"] == 4 and meta["smtpTransaction"] is True
                    and env["from"] == SENDER and env["to"] == own["matchedRecipients"] and len(env["to"]) == 1
                    and own["ingestAccountId"] == "gorge", "Notification ingress mismatch")
            address = env["to"][0]
            row = self.keys.get((digest, address))
            require(row is not None and row["copy_id"] in planned, "Unknown notification copy")
            label = row["copy_id"]
            require(label not in observed and raw_by_label[label] == raw, "Duplicate or different notification")
            pre = row.get("phase") == "pre"
            box = (retained if pre else current)[address]
            tx = own["transactionId"]
            require(own["mailboxId"] == box and own["routeRevisions"] == [1 if pre else 2]
                    and type(own["routeRevisions"][0]) is int and isinstance(tx, str) and tx,
                    "Notification ownership mismatch")
            stable = (key, own, env, meta.get("attachments"), meta["sequence"])
            if label in self._private:
                require(self._private[label] == stable, "Stored notification changed")
            self._private[label] = stable
            self.ids[label] = key
            transactions.setdefault(tx, []).append(label)
            owner = ("pending" if stage == "pending" else "isolated") if pre else row["subject"]
            observed[label] = dict(owner=owner, route=ROUTES[row["subject"]], read=meta["read"],
                                   copy_sha256=digest, ics_sha256=_calendar(mail, key, meta, row))
        shared = [sorted(v) for v in transactions.values() if len(v) > 1]
        require(shared == ([[CONTROL, "SIM-Control-E-B"]] if CONTROL in planned else [])
                and len(set(self.ids.values())) == len(self.ids) and set(self.ids) == set(raw_by_label)
                and signoff._digest(observed) == signoff._digest(planned), "Stored notification set changed")
        if stage == "control":
            self.transactions = len(transactions)
        if stopped:
            removed = {key for label, key in self.ids.items() if label not in planned}
            require(len(removed) == 2 and all(not (mail / key).exists() for key in removed),
                    "Deleted invitation left a local directory")
        self.stages[stage] = summary(observed)
        return observed
