"""Track SIM-01 on-disk copies across the P04 explicit-history exercise."""
from collections import Counter
from contextlib import closing
from copy import deepcopy
from email import policy
from email.parser import BytesParser
from hashlib import sha256
import sqlite3

import context19
import check
import delivery
from delivery_mock import COPY, ICS
from history_mock import A, B, COPIES
import lab
from lab import require

# Only these stages add messages. Labels are the public keys, never the real IDs.
ARRIVALS = {
    "pending": ("SIM-Past-A", "SIM-Past-B"),
    "first_login": (),
    "bound": ("SIM-Copy-B-01", "SIM-Copy-A-01"),
    "first_restart": (),
    "blocked": (),
    "pending_a2": ("SIM-Past-A2",),
    "rotated": (),
    "reassigned": (),
    "future": ("SIM-Copy-A-02", "SIM-Copy-B-02"),
    "restart": (),
}
PERSONAL = {"SIM-Copy-A-01": A, "SIM-Copy-B-01": B, "SIM-Copy-A-02": A, "SIM-Copy-B-02": B}
FIRST = {label: stage for stage, labels in ARRIVALS.items() for label in labels}


def _reference(copies):
    require(set(copies) == set(COPIES) == set(FIRST), "Incomplete SIM-01 reference")
    result = {}
    for label, address in COPIES.items():
        owner = PERSONAL.get(label, "isolated")
        before = "not_delivered" if FIRST[label] == "future" else owner
        body = sha256(("Mock content for " + label).encode()).hexdigest()
        require(copies[label] == dict(address=address, sha256=body, before=before, after=before, reopened=owner),
                "Wrong explicit-history sample")
        revision = 4 if label == "SIM-Copy-B-02" else 2 if label in PERSONAL else 1
        result[label] = dict(owner=owner, route="SIM-Route-" + address.split("@")[0].upper(),
                             revision=revision, body_sha256=body, first_seen=FIRST[label])
    return result


def _mailboxes(root, stage, labels):
    """Use active WAL reads while running. A stopped copy must be checkpointed."""
    path = root / "control/control.sqlite"
    running = (root / "listeners.json").exists()
    if not running:
        require(not any(path.with_name(path.name + ext).exists() for ext in ("-wal", "-shm", "-journal")),
                "Unsettled control database")
    people = 0 if stage == "pending" else 2
    uri = path.as_uri() + "?mode=ro" + ("" if running else "&immutable=1")
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        boxes = db.execute("""
            SELECT m.id,m.state,m.owner_identity_id,i.subject
              FROM mailbox m LEFT JOIN identity i ON i.personal_mailbox_id=m.id
                 AND i.id=m.owner_identity_id AND i.namespace='main'
             WHERE m.merged_into_id IS NULL AND m.retired_at IS NULL
        """).fetchall()
        # A route follows its new holder. The first binding audit retains the
        # old pending mailbox even after that route is blocked or reassigned.
        origins = db.execute("""
            SELECT address,mailbox_id,'pending' FROM recipient_route
             WHERE namespace='main' AND state='pending' AND revision=1
            UNION ALL
            SELECT r.address,a.source_id,'isolated'
              FROM binding_audit a JOIN recipient_route r ON r.id=a.route_id
             WHERE r.namespace='main' AND a.evidence='trusted_login' AND a.revision=2
        """).fetchall()
        require(db.execute("SELECT count(*) FROM mailbox").fetchone() == (len(boxes),)
                and db.execute("SELECT count(*) FROM identity").fetchone() == (people,)
                and db.execute("SELECT count(*) FROM merge_journal").fetchone() == (0,),
                "Unexpected merged or retired mailbox")
    personal, pending = {}, set()
    for box, state, identity, subject in boxes:
        if state == "personal":
            require(identity and subject in ("local-a", "local-b") and subject not in personal,
                    "Broken personal mailbox relationship")
            personal[subject] = (box, identity)
        else:
            require(state == "pending" and identity is None, "Unexpected owner of pending mailbox")
            pending.add(box)
    require(len(personal) == people, "Unexpected personal boxes")
    history = {address: (box, state) for address, box, state in origins}
    addresses = {_address(k) for k in labels if k not in PERSONAL}
    require(set(history) == addresses and len(origins) == len(addresses) == len(pending)
            and {box for box, _ in history.values()} == pending, "Historical mailbox mismatch")
    return personal, history


def _address(label):
    return COPIES[label].partition("@")[0] + lab.DOMAIN


def _message(raw, meta, ref):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    label = str(msg["Subject"])
    require(label in ref and msg.get_all("Subject") == [label]
            and not any(p.defects for p in msg.walk()), "Invalid sample EML")
    sender = delivery.SENDER if label == COPY else "sender" + lab.DOMAIN
    recipient = _address(label)
    env, own = meta["envelope"], meta["ownership"]
    require(meta["version"] == 4 and meta["smtpTransaction"] is True
            and msg.get_all("From") == [sender] and msg.get_all("To") == [recipient]
            and env["from"] == sender and env["to"] == own["matchedRecipients"] == [recipient]
            and own["ingestAccountId"] == "gorge" and isinstance(own["transactionId"], str)
            and own["transactionId"] and own["routeRevisions"] == [ref[label]["revision"]]
            and type(own["routeRevisions"][0]) is int, "Envelope or ingress route mismatch")
    parts = meta.get("attachments", [])
    if label == COPY:
        body = delivery.check_message(msg).body
        require(len(parts) == 1 and parts[0]["size"] == len(ICS)
                and parts[0]["contentSha256"] == sha256(ICS).hexdigest(), "Calendar metadata changed")
    else:
        require(not parts and not msg.is_multipart() and msg.get_content_type() == "text/plain"
                and delivery.HEADER not in msg, "Unexpected sample payload")
        body = msg.get_payload(decode=True)
    require(sha256(body).hexdigest() == ref[label]["body_sha256"], "Wrong SIM-01 body")
    return label


class CopyHistory:
    def __init__(self, copies):
        self._ref = _reference(copies)
        self._stages = {}
        self._private = {}

    def ids(self):
        """Private in-memory map for the caller's independent HTTP observations."""
        return {label: row[0] for label, row in self._private.items()}

    def _scan(self, root, stage, labels):
        personal, history = _mailboxes(root, stage, labels)
        mail = root / "mail"
        sidecars = mail / ".owlmail-meta"
        ids = {p.stem for p in mail.glob("*.eml")}
        require(len(ids) == len(labels) and ids == {p.stem for p in sidecars.glob("*.json")},
                "Extra or missing EML or metadata")
        owners, rows, transactions = {}, {}, set()
        for key in ids:
            raw = (mail / (key + ".eml")).read_bytes()
            meta = check.read(sidecars / (key + ".json"))
            label = _message(raw, meta, self._ref)
            own = meta["ownership"]
            require(meta["id"] == key and label in labels and label not in rows
                    and own["transactionId"] not in transactions, "Inconsistent copy ID or transaction")
            transactions.add(own["transactionId"])
            if label in PERSONAL:
                owner = PERSONAL[label]
                box, identity = personal["local-" + owner[-1].lower()]
            else:
                box, owner = history[_address(label)]
                identity = None
                expected = "pending" if stage == FIRST[label] else "isolated"
                require(owner == expected, "Wrong historical state")
            require(own["mailboxId"] == box, "Copy changed mailbox")
            owners[label] = owner
            # Read state can legitimately change. The delivery and bytes cannot.
            rows[label] = (key, identity, own, meta["envelope"], meta.get("attachments"), sha256(raw).digest())
        require(self._private.items() <= rows.items(), "Changed historical copy")
        return rows, owners

    def check(self, root, stage, visible):
        require(len(self._stages) < len(ARRIVALS) and stage == tuple(ARRIVALS)[len(self._stages)],
                "Unexpected history stage")
        labels = set(self._private).union(ARRIVALS[stage])
        rows, owners = self._scan(root, stage, labels)
        require(visible == {k: rows[k][0] for k in labels if k in PERSONAL}, "API and stored IDs differ")
        self._private = rows
        counts = Counter(owners.values())
        self._stages[stage] = dict(owners=owners, visible={u: counts[u] for u in (A, B)},
                                   pending=counts["pending"], isolated=counts["isolated"])

    def verify(self, root):
        require(self._stages.keys() == ARRIVALS.keys() and not (root / "listeners.json").exists(),
                "Incomplete or running history")
        self._scan(root, "restart", set(self._ref))
        return dict(stages=deepcopy(self._stages), copies=deepcopy(self._ref), stable_ids=True, stable_eml=True,
                    stable_envelopes=True, stable_mailboxes=True, ics_sha256=sha256(ICS).hexdigest(),
                    target_tested=False)
