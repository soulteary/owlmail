"""T16.2. Join the current SIM-01 inputs to a new, otherwise empty mailbox lab."""
from base64 import b64encode
from contextlib import closing
from http.client import HTTPConnection
import socket

import context19
import authority
import calendar_delivery as calendar
import delivery
import identity
import lab
from lab import require
import loopback
import notification_store as store
from notification_store import ADDRESSES, STAGES
import personal_notifications as personal
import review_decision
import signoff


def _summary(ref):
    checks = {stage: store.summary(store.expected(ref, stage)) for stage in STAGES}
    require(ref["stages"] == dict(first_login=checks["first_login"]["visible"], post_login=checks["post"]["visible"],
                                  with_control=checks["control"]["visible"], read=checks["read"]["read"],
                                  final=checks["final"]["visible"])
            and checks["final"]["isolated"] == ref["retained"] == 4, "Unexpected notification stages")
    final = store.expected(ref, "final")
    require(set(final) == set(ref["manifest"]), "Unexpected stored notifications")
    for label, item in ref["manifest"].items():
        saved = final[label]
        require((item["owner"] or "isolated") == saved["owner"] and item["read"] is saved["read"]
                and item["copy_sha256"] == saved["copy_sha256"] and item["ics_sha256"] == saved["ics_sha256"],
                "Invalid retained notification")
    return dict(checkpoints=checks, stages=ref["stages"], final=final, isolation=ref["isolation"],
                zip_entries=ref["zip_entries"])


def _links(ref, sent):
    def redacted(item):
        return dict({k: v for k, v in item.items() if k != "recipient"}, route=store.ROUTES[item["subject"]])

    controls = ref["control"]
    require(sent["receipts"] == [redacted(row) for row in ref["receipts"]]
            and sent["control"] == dict(run_id=controls["run_id"], copies=[redacted(r) for r in controls["copies"]])
            and len(sent["traces"]) == 8, "Notification or control mapping changed")
    for row in ref["receipts"]:
        trace = sent["traces"].get(row["delivery_id"])
        require(trace and all(trace[k] == row[k] for k in ("task_id", "receipt_id", "copy_id", "attempt", "state"))
                and trace["lease_valid"] is True and trace["projection_revision"] == row["revision"]
                and trace["projection_pending"] is False, "Wrong notification handoff")


def offline(data, tasks):
    calendar_run = calendar.offline(data, tasks)
    ref = store.reference(data)
    require(calendar_run["model_sha256"] == store.BASELINE and calendar_run["events"] == ref["events"]
            and calendar_run["review_sha256"] == tasks["T02.3"]["review_sha256"]
            and calendar_run["first_delivery_sha256"] == signoff._digest(tasks["T16.1"]),
            "Wrong notification prerequisites")
    _links(ref, calendar_run)
    return dict(kind="mock", task="T16.2", source="offline", policy=store.POLICY, calendar=calendar_run,
                **_summary(ref), browser=None, local_process=False, target_tested=False, pilot_approved=False,
                release_approved=False, public_gate="keep_closed")


def _smtp_only(client):
    """Repeat the U2 account-role contract with the lab's own ephemeral SMTP fixture."""
    auth = b64encode(("gorge:" + client.password).encode()).decode("ascii")
    with closing(HTTPConnection(lab.HOST, client.web, timeout=8)) as conn:
        conn.request("GET", "/api/v1/emails", headers={"Authorization": "Basic " + auth})
        response = conn.getresponse()
        require(response.status == 401 and not response.getheader("X-OwlMail-Identity"),
                "Expected SMTP-only account")
        response.read()
    return 401


def _view(client, ids, rows):
    for user, opts in personal.USERS.items():
        wanted = {ids[label]: item["read"] for label, item in rows.items() if item["owner"] == user}
        page = client.get("/emails", **opts)
        actual = {r["id"]: r["read"] for r in page["emails"]}
        require(page["total"] == len(page["emails"]) == len(wanted)
                and signoff._digest(actual) == signoff._digest(wanted), "Different stored and visible notifications")


def _reconcile(expected, observed, api, browser):
    require(signoff._digest(observed) == signoff._digest(expected["checkpoints"])
            and api["isolation"] == expected["isolation"] and api["zip_entries"] == expected["zip_entries"]
            and api["stages"] == {name: observed[key][field] for name, key, field in (
                ("with_control", "control", "visible"), ("read", "read", "read"),
                ("deleted", "deleted", "visible"), ("final", "final", "visible"))},
            "Notification stage or personal API mismatch")
    downloads = {user: {} for user in ADDRESSES}
    for row in expected["calendar"]["receipts"] + expected["calendar"]["control"]["copies"]:
        if row.get("phase") != "pre":
            downloads[row["subject"]][row["copy_id"]] = dict(copy_sha256=row["copy_sha256"],
                                                            ics_sha256=row.get("ics_sha256"))
    require(downloads == api["downloads"], "API downloads differ from original invitations")
    if browser is not None:
        # JSON object order changes when joint reports are saved with sort_keys.
        require(isinstance(browser, dict) and set(browser) == set(STAGES[1:]), "Missing browser stage")
        for key, result in browser.items():
            require(result["stage"] == key and result["engine"] == "chromium"
                    and result["visible"] == result["zip_entries"] == observed[key]["visible"]
                    and result["read"] == observed[key]["read"] and result["target_tested"] is False
                    and sum(result["calendars"].values()) + observed[key]["isolated"] == observed[key]["calendars"]
                    and all(result[k] is True for k in ("rendered", "source_matches", "zip_matches", "read_only")),
                    "Browser and mailbox differ")


def _exercise(client, root, data, offline_tasks, expected, browser):
    ledger = store.Store(store.reference(data))
    raw, tokens = {}, {}
    views = {} if browser else None

    def send(message, wire):
        items = message["copies"] if "run_id" in message else [message]
        recipients = [ADDRESSES[item["subject"]] for item in items]
        with delivery._session(client) as smtp:
            require(smtp.sendmail(store.SENDER, recipients, wire) == {}, "Notification not accepted")
        for item in items:
            require(item["copy_id"] not in raw, "Duplicate receipt")
            raw[item["copy_id"]] = wire

    def observe(stage):
        rows = ledger.scan(root, stage, raw)
        _view(client, ledger.ids, rows)
        if browser:
            import browser_notifications
            views[stage] = browser_notifications.observe(client, ledger.ids, ADDRESSES, raw, stage)
            _view(client, ledger.ids, rows)

    def login():
        # No personal HTTP request before the pending rows have been counted.
        ledger.scan(root, "pending", raw)
        for opts in personal.USERS.values():
            identity._status(client.get("/me/mailbox", **opts), "bound")
        observe("first_login")

    def after_post():
        observe("post")
        tokens.update(personal.cursors(client, ADDRESSES))

    sent = calendar.exercise(data, offline_tasks, send, login, after_post)
    require(signoff._digest(sent) == signoff._digest(expected["calendar"]), "Different outbox or receipts")
    observe("control")
    account_status = _smtp_only(client)
    api = personal.check(client, ledger.ids, ADDRESSES, raw, cursors=tokens, observe=observe)
    _reconcile(expected, ledger.stages, api, views)
    return ledger, raw, dict(calendar=sent, checkpoints=ledger.stages, personal=api, browser=views,
                             smtp_only_status=account_status)


def live(candidate, gated, data, offline_tasks, joint, *, browser=False):
    review_decision.compare(offline_tasks["T02.3"], joint["T02.3"])
    expected = offline_tasks["T16.2"]
    require(joint["temporary_data_removed"] is True and joint["T16.1"]["transport"] == delivery.LOOPBACK
            and joint["T02.3"]["sources"]["stages"]["T16.1"] == signoff._digest(joint["T16.1"])
            and joint["T02.3"]["sources"]["program"]["sha256"] == joint["sha256"],
            "Unverified first delivery or previous lab still present")
    with loopback.programs(candidate, gated) as (scratch, target, pins):
        require(joint["platform"] == target and joint["sha256"] == pins, "Notification program mismatch")
        root = scratch / "business"
        with socket.socket() as sock:
            sock.bind((lab.HOST, 0))
            port = sock.getsockname()[1]
        password = lab.prepare(root, **{"claim-policy": store.POLICY, "pending-cleanup-interval": "1h",
                                        "smtps-port": port})
        require(authority.settings(root) == joint["settings_check"] and not any((root / "mail").iterdir())
                and not any((root / "control").iterdir()), "Expected a fresh matching installation")
        with lab.running(scratch / "candidate", root, password, smtps_port=port) as client:
            ledger, raw, observed = _exercise(client, root, data, offline_tasks, expected, browser)
        final = ledger.scan(root, "final", raw, stopped=True)
        require(final == expected["final"] and authority.settings(root) == joint["settings_check"],
                "Stopped inventory mismatch")
        with lab.running(scratch / "candidate", root, password, smtps_port=port) as client:
            _view(client, ledger.ids, final)
            delivery.check_listener(client)
        require(ledger.scan(root, "final", raw, stopped=True) == final, "Notification restart mismatch")
    return dict(kind="mock", task="T16.2", source="loopback", policy=store.POLICY, **observed,
                review_sha256=joint["T02.3"]["review_sha256"], first_delivery_sha256=signoff._digest(joint["T16.1"]),
                transport=delivery.LOOPBACK, smtp_transactions=ledger.transactions,
                stored_at_peak=ledger.stages["control"]["copies"], final=final, deleted_files_removed=True,
                fresh_store=True, stopped_store_matches=True, restart_matches=True, temporary_data_removed=True,
                local_process=True, target_tested=False, pilot_approved=False, release_approved=False,
                public_gate="keep_closed")
