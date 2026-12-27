"""T02.1. Keep SIM-01 upstream decisions separate from local OwlMail observations."""
from contextlib import closing
from http.client import HTTPConnection
import json
import sqlite3

import context19  # Make the shared preflight and candidate helpers available.
import delivery_mock
import identity_mock
import lab
import proxy_mock
from lab import require
from rehearsal_common import require_mock


# Each expected decision is independent of the model's own self-checks.
DECISIONS = {
    "unauthorized": ("untrusted_peer", "auth_failed", "missing_subject", "subject_changed"),
    "unavailable": ("auth_timeout", "control_unavailable"),
    "unbound": ("no_email",),
    "verification_required": (
        "missing_evidence", "client_fields_removed", "non_session", "non_warden",
        "password", "sms", "totp", "directory", "amr", "wrong_channel", "wrong_inbox",
        "wrong_subject", "wrong_version", "challenge_mismatch", "challenge_failed",
        "local_case", "plus_tag", "future_evidence", "expired", "email_changed", "email_restored",
    ),
    "bound": ("verified_a", "verified_b", "before_expiry"),
    "conflict": ("conflict",),
}
STOPPED = ("untrusted_peer", "auth_failed", "auth_timeout", "subject_changed")
EXISTING = ("before_expiry", "expired", "email_changed", "email_restored")


def offline(data):
    require_mock(data)
    result = identity_mock.run(data)
    cfg = data["T02.0"]
    routes = {"a@orchard.test": "SIM-A", "b@orchard.test": "SIM-B"}
    require(result["verified_routes"] == routes == delivery_mock.ROUTES and result["retained"] == 2
            and result["assertion_ttl_seconds"] == 86400, "Unexpected SIM-01 identity scope")
    cases = result["cases"]
    require(len(cases) == result["case_count"] == 32, "Incomplete identity decisions")
    for state, names in DECISIONS.items():
        for name in names:
            expected = dict(status={"unauthorized": 401, "unavailable": 503}.get(state, 200),
                            delivery_state=state, history_state="retained" if state == "bound" else "none",
                            forwarded=name not in STOPPED, visible=["SIM-Existing-A"] if name in EXISTING else [])
            require(cases.get(name) == expected and cases[name]["forwarded"] is expected["forwarded"],
                    "Unexpected identity decision for " + name)
    proxy = proxy_mock.review(data, result)
    channels = {cfg["participant_" + u + "_ref"]: cfg["channel_" + u + "_ref"] for u in ("a", "b")}
    return dict(kind="mock", task="T02.1", target_tested=False, namespace=cfg["namespace_ref"],
                claim_policy=cfg["claim_policy"], assumed_channels=channels, proxy_ref=proxy["proxy_ref"],
                forwarding=proxy["checks"], directory_ref=cfg["directory_ref"],
                assertion_ttl_seconds=result["assertion_ttl_seconds"], retained=result["retained"],
                verified_routes={"SIM-Route-A": routes["a@orchard.test"], "SIM-Route-B": routes["b@orchard.test"]},
                case_count=len(cases), cases=cases)


def _routes(root, bound):
    """Observe committed rows, including SQLite WAL changes while OwlMail runs."""
    uri = (root / "control/control.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        rows = db.execute("""
            SELECT r.namespace, r.address, r.state, r.revision, m.state, i.subject
            FROM recipient_route r LEFT JOIN mailbox m ON r.mailbox_id=m.id
            LEFT JOIN identity i ON i.id=m.owner_identity_id AND i.personal_mailbox_id=m.id
                                 AND i.namespace=r.namespace
            ORDER BY r.address
        """).fetchall()
        expected = [("main", u + lab.DOMAIN, "bound", 2, "personal", "local-" + u) if u in bound
                    else ("main", u + lab.DOMAIN, "pending", 1, "pending", None) for u in ("a", "b")]
        require(rows == expected, "Route ownership or revision changed")
        pending = db.execute("SELECT count(*) FROM mailbox WHERE state='pending' AND retired_at IS NULL")
        require(pending.fetchone() == (2,), "Pending history changed")
    return {"SIM-Route-" + role: dict(state=row[2], revision=row[3], owner="SIM-" + role if row[5] else None)
            for role, row in zip(("A", "B"), rows)}


def _no_email(client, path):
    # lab.Client always adds an email for a nonempty user. Exercise subject alone.
    with closing(HTTPConnection(lab.HOST, client.web, timeout=8)) as conn:
        conn.request("GET", "/api/v1" + path, headers={identity_mock.USER: "local-a"})
        response = conn.getresponse()
        require(response.status == 200 and response.getheader("X-OwlMail-Identity")
                and response.getheader("Cache-Control") == "private, no-store", "Subject-only request failed")
        return json.loads(response.read())


def _status(row, expected):
    history = "retained" if expected == "bound" else "none"
    require(row["mailbox_state"] == "ready" and row["delivery_state"] == expected
            and row["history_state"] == history, "Unexpected local mailbox state")
    return dict(delivery_state=row["delivery_state"], history_state=row["history_state"])


def live(client, root):
    """Run between the two historical deliveries and the first new notification."""
    settings = json.loads((root / "config/settings.json").read_text())
    require(settings["identity-trusted-proxies"] == lab.HOST + "/32"
            and settings["identity-namespace"] == "main" and settings["claim-policy"] == "explicit-history",
            "Unexpected identity configuration")
    pending = _routes(root, "")
    client.http("GET", "/emails", None, status=401)
    unverified = _status(client.get("/me/mailbox", "a", verified=False), "verification_required")
    client.mailbox("a", [], verified=False)
    _routes(root, "")
    subject_only = _status(_no_email(client, "/me/mailbox"), "unbound")
    box = _no_email(client, "/emails")
    require(box["total"] == 0 and box["emails"] == [], "Expected empty subject-only mailbox")
    _routes(root, "")
    first = {}
    for user, bound in (("a", "a"), ("b", "ab")):
        state = _status(client.get("/me/mailbox", user), "bound")
        client.mailbox(user, [])
        first["SIM-" + user.upper()] = dict(**state, visible=[])
        _routes(root, bound)
    conflict = _status(client.get("/me/mailbox", "b", alias="a"), "conflict")
    client.mailbox("b", [], alias="a")
    return dict(kind="mock", task="T02.1", target_tested=False, missing_identity_status=401,
                missing_evidence=dict(**unverified, visible=[]),
                no_email=dict(**subject_only, visible=[]), before_binding=pending, first_login=first,
                conflict=dict(**conflict, visible=[]), routes=_routes(root, "ab"), retained=2)


def after_delivery(client, root):
    """Replay downstream assertions on B's first copy without sending more mail."""
    label = delivery_mock.COPY
    copy_id = client.mailbox("b", [label])[label]["id"]
    states = {}
    for name, alias, verified in (("current", "b", True), ("expired", "b", False),
                                  ("email_changed", "a2", False), ("email_restored", "b", False)):
        status = client.get("/me/mailbox", "b", alias=alias, verified=verified)
        result = _status(status, "bound" if verified else "verification_required")
        box = client.mailbox("b", [label], alias=alias, verified=verified)
        require(box[label]["id"] == copy_id, "Identity refresh changed B's copy")
        _routes(root, "ab")
        states[name] = dict(**result, visible=[label])
    client.mailbox("a", [])
    client.http("GET", "/emails/{id}", "a", id=copy_id, status=404)
    return dict(assertions=states, same_copy=True, cross_read_status=404, routes=_routes(root, "ab"))
