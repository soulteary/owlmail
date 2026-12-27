"""T17.3. Preserve a single post-checkpoint delivery in an isolated, read-only evidence set."""
from email.message import EmailMessage
from email.policy import SMTP
from hashlib import sha256
import json
import os
import stat
from time import monotonic_ns
from typing import NamedTuple
from urllib.parse import quote

import context19
import check
import copy_history
import delivery
import delivery_mock
from history_mock import A, B
from lab import require
from personal_notifications import USERS
import reassignment
import recovery
from rehearsal_common import require_mock
from restore_mock import DELTA
import route_audit


DELIVERY = "SIM-Delta-Delivery"
CALENDAR = delivery_mock.ICS.replace(b"SIM-Event-01", b"SIM-Delta-Event")
SENDER, RECIPIENT = "a2@example.test", "a@example.test"
ROUTES = {"SIM-Route-A": dict(owner=B, revision=4, state="bound"),
          "SIM-Route-A2": dict(owner=A, revision=2, state="bound"),
          "SIM-Route-B": dict(owner=B, revision=3, state="blocked")}


def _json(row):
    return json.dumps(row, sort_keys=True).encode("ascii")


def _message():
    msg = EmailMessage(policy=SMTP)
    msg["From"], msg["To"] = SENDER, RECIPIENT
    msg["Subject"], msg[delivery.HEADER] = DELTA, DELIVERY
    msg.set_content("Mock content for " + DELTA)
    msg.add_attachment(CALENDAR, maintype="text", subtype="calendar", cte="base64", filename=DELTA + ".ics")
    msg.set_boundary("SIM-Delta-mixed")
    return msg.as_bytes()


def _write(path, body):
    with path.open("xb") as stream:
        path.chmod(0o400)
        stream.write(body)
        stream.flush()
        os.fsync(stream.fileno())


def _layout(branch, storage):
    require(branch.is_dir() and not branch.is_symlink() and storage.is_dir() and not storage.is_symlink()
            and branch.resolve() != storage.resolve() and branch.resolve() not in storage.resolve().parents
            and stat.S_IMODE(storage.stat().st_mode) == 0o700 and not any(storage.iterdir()),
            "Expected a separate empty private delta folder")


class _Base(NamedTuple):
    routes: dict
    upstream: dict
    files: dict
    ids: set


def _base(root):
    """Bind the real checkpoint, including the exact seven read flags and prior delivery record."""
    routes = route_audit._read(root)
    require(route_audit._public(routes.routes) == ROUTES, "Delta requires the post-reassignment routes")
    delivery.inspect(root)
    mail = root / "mail"
    ids = {p.stem for p in mail.glob("*.eml")}
    require(ids == {p.stem for p in (mail / ".owlmail-meta").glob("*.json")}, "Unpaired mail and metadata")
    files = recovery._manifest(mail)
    # Keep sidecars, EML and *all* visible files, including orphan attachments.
    # The service also maintains its own hidden runtime state.
    snapshot = {name: row for name, row in files.items()
                if not name.startswith(".") or name.endswith(".eml") or name.startswith(".owlmail-meta/")}
    return _Base(routes.routes, recovery._manifest(root / "upstream"), snapshot, ids)


def _views(client, extra=False):
    result = {}
    for user, opts in USERS.items():
        labels = [k for k, owner in copy_history.PERSONAL.items() if owner == user]
        if extra and user == B:
            labels.append(DELTA)
        rows = client.mailbox(expected=labels, **opts)
        result.update({label: (row["id"], row["read"]) for label, row in rows.items()})
    return result


def _deliver(client, wire, storage, attempt):
    reassignment.current(client)
    before = _views(client)
    # The receiver must really accept the bytes. Only the sender's missing
    # final response is simulated; no path can retry this submission.
    with delivery._session(client) as smtp:
        require(smtp.sendmail(SENDER, [RECIPIENT], wire) == {}, "Delta submission failed")
    _write(storage / "attempt.json", attempt)
    after = _views(client, extra=True)
    key, read = after.pop(DELTA)
    require(after == before and read is False and key not in {row[0] for row in before.values()},
            "Delta changed an existing personal copy")
    opts = dict(USERS[B], id=key)
    client.http("GET", "/emails/{id}/raw", status=404, id=key, **USERS[A])
    require(client.http("GET", "/emails/{id}/raw", **opts) == wire, "Delta receiver bytes differ")
    files = client.get("/emails/{id}", **opts)["attachments"]
    require(len(files) == 1 and files[0]["fileName"] == DELTA + ".ics", "Missing delta calendar")
    received = client.http("GET", "/emails/{id}/attachments/{filename}",
                           filename=quote(files[0]["generatedFileName"], safe=""), **opts)
    require(received == CALENDAR, "Delta attachment changed")
    return key


def _receipt(branch, base, key, wire):
    current = _base(branch)
    require(current.routes == base.routes and current.upstream == base.upstream
            and base.files.items() <= current.files.items() and key not in base.ids
            and current.ids == base.ids | {key}, "Unexpected post-checkpoint writes")
    mail = branch / "mail"
    path = mail / ".owlmail-meta" / (key + ".json")
    row = check.read(path)
    own = row["ownership"]
    require(row["id"] == key and row["read"] is False and row["smtpTransaction"] is True and row["version"] == 4
            and own["ingestAccountId"] == "gorge" and own["mailboxId"] == current.routes["a"]["mailbox_id"]
            and isinstance(own["transactionId"], str) and own["transactionId"]
            and own["routeRevisions"] == [4] and own["matchedRecipients"] == row["envelope"]["to"] == [RECIPIENT]
            and row["envelope"]["from"] == SENDER and (mail / (key + ".eml")).read_bytes() == wire,
            "Wrong delta copy, receipt or route")
    parts = row["attachments"]
    require(len(parts) == 1 and parts[0]["storage"] == "local" and parts[0]["size"] == len(CALENDAR)
            and parts[0]["contentSha256"] == sha256(CALENDAR).hexdigest(), "Wrong delta calendar metadata")
    name = parts[0]["generatedFileName"]
    folder = mail / key
    require(current.files.keys() - base.files.keys() == {key, key + ".eml", key + "/" + name,
                                                        ".owlmail-meta/" + key + ".json"},
            "Unexpected additional mail files")
    require([p.name for p in folder.iterdir()] == [name] and (folder / name).read_bytes() == CALENDAR,
            "Stored delta attachment missing")
    return path.read_bytes()


class _Delta:
    def __init__(self, data, branch, storage, base, entries, attempt):
        self.branch, self.storage = branch, storage
        self.base, self.entries = base, entries
        self.attempt = attempt
        self.owner = data["T16.0"]["reconciliation_owner_ref"]
        self.custodian = data["T17.0"]["storage_owner_ref"]
        self._check()
        self.captured_ns = monotonic_ns()

    def _check(self):
        require(recovery._manifest(self.storage) == self.entries
                and (self.storage / "attempt.json").read_bytes() == self.attempt,
                "Delta preservation set changed")

    def reconcile(self, restored, rollback):
        self._check()
        roots = [self.storage, self.branch, restored, rollback]
        paths = {p.resolve() for p in roots}
        require(len(paths) == 4 and all(p.is_dir() and not p.is_symlink() for p in roots)
                and all(not paths.intersection(p.parents) for p in paths),
                "Recovery and rollback must be independent")
        for folder in (restored, rollback):
            require(_base(folder) == self.base, "Unplanned change, import or resend on the recovered base")
        return dict(copy_id=DELTA, delivery_id=DELIVERY, recipient_ref=B, route_ref="SIM-Route-A", revision=4,
                    delta_copies=1, delta_attempts=1, automatic_resends=0, outcome="unknown", reconciled=True,
                    receiver_evidence="stored", reply_loss_simulated=True, disposition="copy_preserved_offline",
                    captured_offline=True, imported=False, user_available=False, missing_copies=1, missing_attempts=1,
                    missing_base_copies=0, unrecoverable_copies=0, user_available_delta_copies=0,
                    preserved_files=len(self.entries) - 1, preserved_bytes=sum(r.size or 0 for r in self.entries.values()),
                    raw_sha256=self.entries["delta.eml"].digest.hex(), ics_sha256=self.entries["delta.ics"].digest.hex(),
                    attempt_sha256=self.entries["attempt.json"].digest.hex(), owner_ref=self.owner,
                    storage_owner_ref=self.custodian, next_action="review_import_before_reopening",
                    resend_approved=False, target_tested=False, public_gate="keep_closed")


def capture(data, branch, start, storage):
    """Use the caller's separate recovery branch. Neither serving copy participates."""
    require_mock(data)
    _layout(branch, storage)
    base = _base(branch)
    require(len(base.ids) == 7, "Expected seven checkpoint copies before delta")
    wire = _message()
    cfg = data["T16.0"]
    intent = dict(copy_id=DELTA, delivery_id=DELIVERY, owner=B, revision=4, route_ref="SIM-Route-A",
                  queue_ref=cfg["queue_ref"], worker_ref=cfg["consumer_ref"], attempt=1,
                  target_ref=cfg["smtp_target_ref"], raw_sha256=sha256(wire).hexdigest(), outcome="submitting")
    # Exclusive intent creation precedes the one submission. Even an interrupted
    # capture cannot be started again against the same evidence directory.
    files = {"intent.json": _json(intent)}
    _write(storage / "intent.json", files["intent.json"])
    attempt = _json(dict(intent, outcome="unknown", retry=False, reply_loss_simulated=True))
    with start(branch) as client:
        key = _deliver(client, wire, storage, attempt)
    preserved = {"directory.json": _json(ROUTES), "delta.eml": wire,
                 "delta.ics": CALENDAR, "metadata.json": _receipt(branch, base, key, wire)}
    for name, content in preserved.items():
        _write(storage / name, content)
    files.update(preserved)
    files["attempt.json"] = attempt
    entries = recovery._manifest(storage)
    require(set(entries) == set(files) | {"."} and all(
        entries[name].mode == 0o400 and entries[name].digest == sha256(content).digest()
        for name, content in files.items()), "Incomplete post-checkpoint capture")
    return _Delta(data, branch, storage, base, entries, attempt)
