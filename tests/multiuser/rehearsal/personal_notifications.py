"""T16.2. Observe the two personal APIs in a disposable explicit-history SIM-01 store."""
from hashlib import sha256
from io import BytesIO
import json
import re
from urllib.parse import quote
from zipfile import ZipFile

import context19
from history_mock import A, B
from lab import DOMAIN, require
import notifications_mock as model


RUN = "SIM-Control-E"
USERS = {A: dict(user="a", alias="a2"), B: dict(user="b", alias="a")}
SHARED = {u: "SIM-Copy-E-post-AB-" + u[-1] for u in USERS}
CONTROL = {u: RUN + "-" + u[-1] for u in USERS}
PERSONAL = {u: (f"SIM-Copy-E-post-{u[-1]}-{u[-1]}", SHARED[u], CONTROL[u]) for u in USERS}
ABSENT = "SIM-Absent"


def _routes(addresses):
    require(addresses == {u: opts["alias"] + DOMAIN for u, opts in USERS.items()},
            "Wrong T16.2 lab routes")


def cursors(client, addresses):
    """Take one private cursor per participant before sending the To/Cc control."""
    _routes(addresses)
    return {u: client.get("/emails/cursor", **opts)["cursor"] for u, opts in USERS.items()}


def _fixtures(ids, raw, tokens):
    labels = {f"SIM-Copy-E-{phase}-{group}-{u[-1]}": (f"SIM-Event-E-{phase}-{group}", u)
              for phase in ("pre", "post") for group, members in model.GROUPS.items() for u in members}
    labels.update({ref: (RUN, u) for u, ref in CONTROL.items()})
    require(set(ids) == set(raw) == set(labels) and len(set(ids.values())) == 10 and ABSENT not in ids.values()
            and all(isinstance(v, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", v) for v in ids.values()),
            "Incomplete T16.2 copies")
    require(set(tokens) == set(USERS) and all(isinstance(v, str) and v for v in tokens.values())
            and tokens[A] != tokens[B], "Expected two personal cursors")
    for ref, (event, user) in labels.items():
        address = None if event == RUN else model.ADDRESSES[user]
        require(raw[ref] == model._mime(event, address), "Wrong T16.2 MIME sample")
    return {ref: event for ref, (event, _) in labels.items()}


def _views(client, ids, labels, removed=(), seen=(), *, read_counts=False):
    counts = {}
    for user, opts in USERS.items():
        expected = {ids[ref]: (labels[ref], ref in seen) for ref in PERSONAL[user] if ref not in removed}
        stats = client.get("/emails/stats", **opts)
        total, read = len(expected), sum(flag for _, flag in expected.values())
        require((stats["total"], stats["read"], stats["unread"]) == (total, read, total - read),
                "Unexpected T16.2 mailbox statistics")
        for path, key in (("/emails", "emails"), ("/emails/preview", "previews")):
            page = client.get(path, **opts)
            actual = {row["id"]: (row["subject"], row["read"]) for row in page[key]}
            require(page["total"] == len(page[key]) == total and actual == expected
                    and all(type(flag) is bool for _, flag in actual.values()), "T16.2 mailbox changed")
        counts[user] = stats["read" if read_counts else "total"]
    return counts


def _wait(client, user, other, ids, addresses, tokens):
    def wait(owner, recipient, status=200):
        body = dict(after=tokens[owner], run_id=RUN, recipient=addresses[recipient], timeout_seconds=1)
        return json.loads(client.http("POST", "/emails/wait", body=body, status=status, **USERS[user]))

    # Keep the original MIME To/Cc intact. Filtering uses the lab's SMTP envelope.
    own = wait(user, user)
    require(own["timed_out"] is False and [msg["id"] for msg in own["emails"]] == [ids[CONTROL[user]]],
            "Wrong personal wait result")
    require(wait(other, user, 400)["code"] == "INVALID_REQUEST", "Foreign cursor error changed")
    empty = wait(user, other)
    require(empty["timed_out"] is True and not empty["emails"], "Wrong envelope match")


def _download(client, user, key, event, wire, address, *, other=None):
    opts = dict(USERS[user], id=key)
    item = client.get("/emails/{id}", **opts)
    body = "Agenda " + event
    html = "<p>" + body + "</p>"
    require(item["id"] == key and item["subject"] == event and item["read"] is False
            and item["text"] == body and item["html"] == html and item["envelope"]["to"] == [address]
            and client.http("GET", "/emails/{id}/html", **opts) == html.encode(),
            "Unexpected T16.2 detail or envelope")
    raw = client.http("GET", "/emails/{id}/raw", **opts)
    require(wire == raw == client.http("GET", "/emails/{id}/source", **opts), "T16.2 raw bytes differ")
    files = item["attachments"]
    digest = None
    if event == RUN:
        require(not files and item["run_id"] == RUN, "Invalid control")
    else:
        require(len(files) == 1 and files[0]["fileName"] == event + ".ics"
                and files[0]["contentType"] == "text/calendar", "Missing calendar")
        filename = quote(files[0]["generatedFileName"], safe="")
        path = "/emails/{id}/attachments/{filename}"
        calendar = client.http("GET", path, filename=filename, **opts)
        require(calendar == model._calendar(event) and files[0]["size"] == len(calendar), "Wrong calendar")
        if other is not None:
            # Reuse the exact resource from the successful download in this fixed synthetic pair.
            hidden = client.http("GET", path, filename=filename, id=key, status=404, **USERS[other])
            require(json.loads(hidden)["code"] == "EMAIL_NOT_FOUND", "Unexpected calendar scope")
        digest = sha256(calendar).hexdigest()
    return dict(copy_sha256=sha256(raw).hexdigest(), ics_sha256=digest)


def _export(client, user, ids, raw):
    expected = {ids[ref] + ".eml": raw[ref] for ref in PERSONAL[user]}
    payload = client.http("GET", "/emails/export", **USERS[user])
    with ZipFile(BytesIO(payload)) as archive:
        require(sorted(archive.namelist()) == sorted(expected)
                and all(archive.read(name) == wire for name, wire in expected.items()), "Wrong personal ZIP")
        return len(archive.namelist())


def _isolation(client, user, other, ids, labels):
    opts = USERS[user]
    missing = client.http("GET", "/emails/{id}", id=ABSENT, status=404, **opts)
    require(json.loads(missing)["code"] == "EMAIL_NOT_FOUND", "Unexpected absent response")
    for ref, key in ids.items():
        if ref not in PERSONAL[user]:
            for suffix in ("", "/html", "/raw", "/source"):
                require(client.http("GET", "/emails/{id}" + suffix, id=key, status=404, **opts) == missing,
                        "Unexpected hidden-copy response")
    # Put an owned copy first. A failed selection must not partially change either box.
    for foreign in (ids[SHARED[other]], ABSENT):
        keys = [ids[SHARED[user]], foreign]
        for method, path in (("PATCH", "/emails/batch/read"), ("DELETE", "/emails/batch")):
            require(client.http(method, path, body=dict(ids=keys), status=404, **opts) == missing,
                    "Unexpected mixed batch response")
            _views(client, ids, labels)
        require(client.http("GET", "/emails/export?ids={keys}", keys=",".join(keys), status=404,
                            **opts) == missing, "Unexpected mixed export response")


def check(client, ids, addresses, raw_by_label, *, cursors, observe=None):
    """Take only fixed synthetic samples; never return IDs, addresses, cursors or content."""
    _routes(addresses)
    labels = _fixtures(ids, raw_by_label, cursors)
    stages = dict(with_control=_views(client, ids, labels))
    downloads, exports = {}, {}
    for user, other in ((A, B), (B, A)):
        _wait(client, user, other, ids, addresses, cursors)
        _isolation(client, user, other, ids, labels)
        downloads[user] = {ref: _download(client, user, ids[ref], labels[ref], raw_by_label[ref],
                                          addresses[user], other=other)
                           for ref in PERSONAL[user]}
        exports[user] = _export(client, user, ids, raw_by_label)

    def stage(name, removed=(), seen=()):
        stages[name] = _views(client, ids, labels, removed, seen, read_counts=name == "read")
        if observe is not None:
            observe(name)

    _views(client, ids, labels)
    client.http("PATCH", "/emails/{id}/read", id=ids[SHARED[A]], **USERS[A])
    stage("read", seen=(SHARED[A],))
    client.http("DELETE", "/emails/{id}", id=ids[SHARED[A]], **USERS[A])
    stage("deleted", removed=(SHARED[A],))
    cleanup = json.loads(client.http("DELETE", "/test-runs/{run}/emails", run=RUN, **USERS[A]))
    require(cleanup == dict(run_id=RUN, deleted=[ids[CONTROL[A]]], failed=[], more_possible=False),
            "Unexpected T16.2 cleanup")
    stage("final", removed=(SHARED[A], CONTROL[A]))
    for ref in (SHARED[A], CONTROL[A]):
        client.http("GET", "/emails/{id}", id=ids[ref], status=404, **USERS[A])
    for ref in PERSONAL[B]:
        require(_download(client, B, ids[ref], labels[ref], raw_by_label[ref], addresses[B]) == downloads[B][ref],
                "Second participant's copy changed")
    isolation = dict(foreign_status=404, missing_status=404, mixed_batch_status=404, foreign_cursor_status=400,
                     batch_unchanged=True, run_scoped=True, other_copy_unchanged=True, zip_matches=True)
    return dict(stages=stages, isolation=isolation, zip_entries=exports, downloads=downloads)
