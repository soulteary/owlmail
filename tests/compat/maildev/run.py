#!/usr/bin/env python3
"""Compare the OwlMail source build with the pinned MailDev package. No service URL or external relay is accepted."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from urllib.parse import quote

from servers import HERE, SAMPLE, TO, instance, require
from source_id import source_id

LIST = "GET /api/email"
SUMMARY = "GET /api/email/summary"
DETAIL = "GET /api/email/:id"
HTML = DETAIL + "/html"
SOURCE = DETAIL + "/source"
DOWNLOAD = DETAIL + "/download"
ATTACH = DETAIL + "/attachment/:filename"
DELETE = "DELETE /api/email/:id"
BULK = "POST /api/email/delete"
CLEAR = "DELETE /api/email/all"
READ = "PATCH /api/email/read-all"
RELAY = "POST /api/email/:id/relay"
OVERRIDE = RELAY + "/:relayTo"
CONFIG = "GET /api/config"
HEALTH = "GET /api/healthz"
RELOAD = "GET /api/reloadMailsFromDirectory"
ROUTES = (LIST, SUMMARY, DETAIL, HTML, SOURCE, DOWNLOAD, ATTACH, DELETE, BULK,
          CLEAR, READ, RELAY, OVERRIDE, CONFIG, HEALTH, RELOAD)
RULES = {
    "allow_then_deny": ([{"allow": "*"}, {"deny": "*@example.test"}], TO, "control@ok.test"),
    "unmatched_allow": ([{"allow": TO}], "other@example.test", TO),
}
OTHER = "alt@example.test"
PINS = {p["project"]: p for p in json.loads((HERE.parents[2] / "docs/comparison-baselines.json").read_text())}
EXPECTED = HERE / "expected.json"


def plain(label, minute):
    return (f"From: sender@example.test\r\nTo: {TO}\r\nSubject: {label}\r\n"
            f"Message-ID: <{label}@example.test>\r\nDate: Tue, 01 Dec 2026 10:{minute:02d}:00 +0000\r\n"
            f"Content-Type: text/plain\r\n\r\nFixture {label}\r\n").encode()


def normalized(value, server, ids):
    if isinstance(value, dict):
        return {k: normalized(v, server, ids) for k, v in value.items()}
    if isinstance(value, list):
        return [normalized(v, server, ids) for v in value]
    if isinstance(value, str):
        value = value.replace(str(server.folder), "<instance>")
        for identifier, label in ids.items():
            value = value.replace(identifier, "<" + label + ">")
        return re.sub(r"^127\.0\.0\.1:\d+$", "127.0.0.1:<port>", value)
    return value


def response(server, ids, method_path, *, identifier="missing", filename="missing", to=OTHER,
             payload=None, query=""):
    method, path = method_path.split()
    path = path.replace(":id", identifier).replace(":filename", quote(filename, safe="")).replace(":relayTo", to)
    status, kind, body, headers = server.request(method, path + query, payload)
    item = {"status": status, "type": kind}
    if isinstance(body, bytes):
        if kind.startswith("text/html"):
            body = body.decode()
        else:
            if method_path in (SOURCE, DOWNLOAD) and status == 200:
                require(body == SAMPLE, "source or download bytes changed")
            body = {"sha256": sha256(body).hexdigest(), "bytes": len(body)}
    item["body"] = body
    if headers.get("Content-Disposition"):
        item["disposition"] = headers["Content-Disposition"]
    if headers.get("Location"):
        check_job_link(headers)
        item["location"] = "/api/v1/relay-jobs/<job>"
    return normalized(item, server, ids)


def listing(server, query=""):
    status, _, values, _ = server.request("GET", "/api/email" + query)
    require(status == 200 and isinstance(values, list), "missing list")
    return values


def unread(server):
    return server.request("GET", "/api/email/summary")[2]["unread"]


def version(server):
    if server.product == "OwlMail":
        info = server.request("GET", "/api/v1/version")[2]
        require(info["version"].lstrip("v") == PINS["OwlMail"]["version"]
                and info["commit"] == (PINS["OwlMail"].get("sha") or source_id()), "unexpected OwlMail version or build identifier")


def config(server):
    item = response(server, {}, CONFIG)
    body = item["body"]
    require(body["version"].lstrip("v") == PINS[server.product]["version"], "unexpected product version")
    body["version"] = "<product-version>"
    if body["smtpPort"] == server.smtp:
        body["smtpPort"] = "<bound SMTP port>"
    return item


def disabled(opts, statuses):
    with instance("OwlMail", opts, compat=False) as server, server.running():
        version(server)
        for route in ROUTES:
            item = response(server, {}, route, payload={"ids": ["missing"]} if route == BULK else None)
            statuses[route] = item["status"]


def wait_job(server, location):
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        status, _, body, _ = server.request("GET", location)
        require(status == 200, "job lookup failed")
        job = body["data"]
        if job["status"] in ("succeeded", "failed"):
            return {"status": job["status"], "attempts": job["attempts"],
                    "recipients": job["confirmedRecipients"]}
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def native_relay(server, identifier, native):
    for recipient in (None, OTHER):
        route = f"/api/v1/emails/{identifier}/actions/relay"
        if recipient:
            route += "/" + recipient
        status, _, body, headers = server.request("POST", route)
        url = headers["Location"]
        require(status == 202 and url and body["data"]["statusUrl"] == url, "native relay not accepted")
        require(body["data"]["job"]["id"] == url.rsplit("/", 1)[-1], "unexpected job ID")
        result = wait_job(server, url)
        require(result["status"] == "succeeded", "native relay failed")
        native["override" if recipient else "original"] = {"accepted": status, "job": result}


def check_mailbox(server, rows, native):
    version(server)
    rows[HEALTH]["get"] = response(server, {}, HEALTH)
    rows[CONFIG]["os_port"] = config(server)
    server.send()
    server.send(plain("second", 2))
    server.send(plain("third", 3))
    raw = listing(server)
    by_subject = {m["subject"]: m["id"] for m in raw}
    require(len(raw) == 3 and set(by_subject) == {"你好", "second", "third"}, "fixture subjects differ")
    sample = by_subject["你好"]
    ids = {mid: ("sample" if title == "你好" else title) for title, mid in by_subject.items()}

    def request(route, **kwargs):
        return response(server, ids, route, **kwargs)

    rows[LIST]["all"] = request(LIST)
    for key, query in [("descending", "?sort=desc&skip=1&limit=1"), ("filtered", "?subject=third"),
                       ("address", "?from.address=sender%40example.test&sort=asc&limit=1")]:
        item = request(LIST, query=query)
        item["body"] = [m["id"] for m in item["body"]]
        rows[LIST][key] = item
    rows[SUMMARY]["page"] = request(SUMMARY, query="?skip=1&limit=1&sort=desc")
    rows[SUMMARY]["search"] = request(SUMMARY, query="?search=Fixture&sort=asc&limit=1&unread=true")
    require(unread(server) == 3, "unexpected initial read state")
    if server.product == "OwlMail":
        status, _, body, _ = server.request("GET", "/api/v1/emails/" + sample)
        native["detail"] = {"http": status, "read": body["read"], "unread": unread(server)}
        require(not body["read"] and unread(server) == 3, "native detail marked read")
    detail = request(DETAIL, identifier=sample)
    rows[DETAIL]["first"] = detail
    rows[DETAIL]["unread_after_first"] = unread(server)
    require(request(DETAIL, identifier=sample) == detail, "repeat detail changed")
    rows[DETAIL]["unread_after_repeat"] = unread(server)
    require(detail["body"]["read"] and unread(server) == 2, "read-on-detail side effect")
    require(detail["body"]["replyTo"][0]["address"] == "help@example.test", "missing Reply-To")
    for route in (HTML, SOURCE, DOWNLOAD):
        rows[route]["sample"] = request(route, identifier=sample)
    for route in (HTML, SOURCE, DOWNLOAD, DETAIL, ATTACH):
        rows[route]["missing_message"] = request(route)
    rows[HTML]["plain_message"] = request(HTML, identifier=by_subject["second"])
    rows[ATTACH]["missing_part"] = request(ATTACH, identifier=sample)
    parts = detail["body"]["attachments"]
    require([p["filename"] for p in parts] == ["pixel.gif", "same.txt", "same.txt"], "unexpected attachments")
    require(len({p["generatedFileName"] for p in parts}) == 3, "duplicate attachment name collision")
    for part in parts:
        rows[ATTACH][part["contentId"]] = request(ATTACH, identifier=sample, filename=part["generatedFileName"])
    for key in ("first", "repeat"):
        rows[READ][key] = request(READ)
        rows[READ][key]["unread"] = unread(server)

    sink = server.sink
    for route, target in [(RELAY, TO), (OVERRIDE, OTHER)]:
        for name, reject in (("accepted", False), ("rejected", True)):
            sink.reject = reject
            sink.deliveries.clear()
            item = request(route, identifier=sample)
            require(sink.deliveries == [[target]], "incorrect downstream recipient")
            item["envelope"] = sink.deliveries[:]
            rows[route][name] = item
        sink.reject = False
        rows[route]["missing_message"] = request(route)
        mail = next(m for m in listing(server) if m["id"] == sample)
        rows[route]["stored_after"] = {"to": mail["to"], "relayedTo": mail.get("relayedTo")}
    rows[OVERRIDE]["invalid"] = request(OVERRIDE, identifier=sample, to="invalid")
    if server.product == "OwlMail":
        native_relay(server, sample, native)

    for key in ("first", "repeat"):
        rows[DELETE][key] = request(DELETE, identifier=by_subject["second"])
        rows[BULK][key] = request(BULK, payload={"ids": [by_subject["third"], "missing", by_subject["third"]]})
    require([m["id"] for m in listing(server)] == [sample], "delete did not preserve fixture")
    rows[BULK]["invalid"] = request(BULK, payload={})
    (server.folder / "mail" / "import01.eml").write_bytes(plain("imported", 5))
    rows[RELOAD]["reload"] = request(RELOAD)
    rows[RELOAD]["after_reload"] = restored(server)


def restored(server):
    return [{"subject": m["subject"], "read": m["read"], "relayedTo": m.get("relayedTo"),
             "attachments": len(m["attachments"])} for m in listing(server, "?sort=asc")]


def restart(server, rows):
    rows[CONFIG]["explicit_port"] = config(server)
    rows[RELOAD]["after_restart"] = restored(server)
    for name in ("first", "repeat"):
        item = response(server, {}, CLEAR)
        item["remaining"] = len(listing(server))
        rows[CLEAR][name] = item


def check_job_link(headers):
    job_id = headers.get("X-OwlMail-Relay-Job-ID")
    require(job_id and headers.get("Location") == "/api/v1/relay-jobs/" + job_id, "missing relay status URL")
    return headers["Location"]


def relay_controls(server):
    """Use a separate synthetic message to check retry behavior after a definite 550."""
    server.send()
    identifier = listing(server)[0]["id"]
    path = f"/api/email/{identifier}/relay/{OTHER}"
    server.sink.reject = True
    status, _, _, headers = server.request("POST", path)
    first = check_job_link(headers)
    result = headers.get("X-OwlMail-Relay-Result")
    require(status == 500 and result == "failed", "definite rejection missing")
    failed = wait_job(server, first)
    require(failed["status"] == "failed" and failed["attempts"] == 1, "expected terminal SMTP rejection")
    server.sink.reject = False
    status, _, body, headers = server.request("POST", first + "/retry")
    retry = headers.get("Location")
    require(status == 202 and retry and retry != first and body["data"]["statusUrl"] == retry,
            "retry needs a separate job")
    done = wait_job(server, retry)
    require(done["status"] == "succeeded" and done["recipients"] == [OTHER], "unexpected retry target")
    repeated = server.request("POST", retry + "/retry")[0]
    require(repeated == 409, "replayed successful job")
    status, _, _, headers = server.request("POST", path)
    direct = check_job_link(headers)
    require(status == 200 and direct != retry and headers.get("X-OwlMail-Relay-Result") == "succeeded",
            "successful relay result missing")
    require(server.sink.deliveries == [[OTHER]] * 3, "unexpected number of SMTP submissions")
    return {"rejection": result, "failed": failed, "retry_status": 202, "new_job": done,
            "retry_successful_job": repeated, "direct_post": "succeeded", "smtp_transactions": 3}


def pending_controls(server, identifier, path):
    status, _, _, headers = server.request("POST", path)
    require(status == 500 and headers.get("X-OwlMail-Relay-Result") == "already_pending"
            and not headers.get("Location") and not headers.get("Retry-After"), "duplicate pending relay")
    blocked = []
    for verb, target, payload in (("DELETE", "/api/email/" + identifier, None),
                                  ("POST", "/api/email/delete", {"ids": [identifier]}),
                                  ("DELETE", "/api/email/all", None)):
        status, _, _, headers = server.request(verb, target, payload)
        require(status == 409 and headers.get("X-OwlMail-Delete-Conflict") == "source_protected",
                "source protection missing")
        blocked.append(status)
    require([m["id"] for m in listing(server)] == [identifier], "relay source disappeared")
    return {"duplicate_post": "already_pending", "delete_http": blocked, "source_preserved": True}


def slow_relay(server, rows, route, controls=None):
    """Hold the local SMTP response across the facade's 30-second wait boundary."""
    server.send()
    identifier = listing(server)[0]["id"]
    sink = server.sink
    sink.resume.clear()
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            start = time.monotonic()
            target = TO if route == RELAY else OTHER
            path = route.split()[1].replace(":id", identifier).replace(":relayTo", target)
            pending = pool.submit(server.request, "POST", path)
            require(sink.received.wait(5), "no delayed DATA")
            if route == RELAY:
                rows[DELETE]["pending"] = response(server, {}, DELETE, identifier=identifier)
            if controls is not None:
                controls[route] = pending_controls(server, identifier, path)
            time.sleep(max(0, start + 28 - time.monotonic()))
            require(not pending.done(), "relay did not wait for downstream")
            time.sleep(max(0, start + 32 - time.monotonic()))
            returned = pending.done()
        finally:
            sink.resume.set()
        status, kind, body, headers = pending.result()
    item = {"status": status, "type": kind, "body": body, "returned_before_ack": returned}
    if server.product == "OwlMail":
        item["after_ack"] = wait_job(server, check_job_link(headers))
        if controls is not None:
            require(status == 500 and returned and headers.get("X-OwlMail-Relay-Result") == "unconfirmed"
                    and not headers.get("Retry-After"), "slow relay must direct callers to check the existing job")
            require(item["after_ack"]["status"] == "succeeded" and item["after_ack"]["attempts"] == 1,
                    "expected one successful submission after the HTTP deadline")
            controls[route]["result_at_timeout"] = "unconfirmed"
    item["remaining_after_ack"] = len(listing(server))
    require(sink.deliveries == [[target]], "unexpected retries or recipients")
    rows[route]["delayed"] = item


def automatic(product, opts, rules, target, control):
    with instance(product, opts, rules=rules) as server:
        with server.running():
            # The control must pass the same rules, so an empty sink cannot pass.
            server.send(plain("target", 7), target)
            server.send(plain("control", 8), control)
            deadline = time.monotonic() + 6
            while [control] not in server.sink.deliveries:
                require(time.monotonic() < deadline, "missing positive control")
                time.sleep(0.05)
            require(len(listing(server)) == 2, "automatic relay changed capture")
        return sorted(server.sink.deliveries)


def exercise(product, opts, rows, rules, native, controls=None):
    with instance(product, opts) as server:
        with server.running():
            check_mailbox(server, rows, native)
        with server.running(explicit=True):
            restart(server, rows)
    for name, spec in RULES.items():
        rules[name] = automatic(product, opts, *spec)
    print(product, "completed ordinary requests and both rules. Checking delayed DATA.", flush=True)

    if controls is not None:
        with instance(product, opts) as server, server.running():
            controls["retry"] = relay_controls(server)

    def delayed(route):
        with instance(product, opts) as server, server.running():
            slow_relay(server, rows, route, controls)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(delayed, (RELAY, OVERRIDE)))


def equal(left, right):
    # bool and int compare equal in Python. The JSON types must stay distinct.
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def compare(left, right):
    if left is None or right is None:
        return {"status": "not_run"}
    if equal(left, right):
        return {"status": "match", "both": left}
    return {"status": "known_difference", "MailDev": left, "OwlMail": right}


def verify(actual, expected):
    changed = []
    for section in ("routes", "rules"):
        for key, row in actual[section].items():
            if row["status"] == "not_run":
                changed.append(key)
            elif not equal(row, expected[section].get(key)):
                row["status"] = "new_difference"
                changed.append(key)
            print(f"{row['status']:16} {key}")
    for key in ("releases", "native", "disabled"):
        if not equal(actual[key], expected[key]):
            print(f"new_difference   {key}")
            changed.append(key)
    if not equal(actual.get("facade_controls"), expected.get("facade_controls")):
        print("new_difference   facade_controls")
        changed.append("facade_controls")
    return not changed and equal(actual, expected)


def snapshot(rows, rules, native, statuses, expected, interrupted):
    results = {}
    for route in ROUTES:
        left, right = rows["MailDev"][route], rows["OwlMail"][route]
        reviewed = expected["routes"].get(route, {})
        # Keep completed comparisons after a failed run. Never count a
        # partially exercised route (e.g. relay without delayed DATA) as a pass.
        partial = interrupted and any(
            reviewed.get(product, reviewed.get("both", {})).keys() - observed.keys()
            for product, observed in (("MailDev", left), ("OwlMail", right))
        )
        results[route] = {"status": "not_run"} if partial else compare(left or None, right or None)
    return {
        "releases": {name: PINS[name]["version"] for name in rows},
        "disabled": statuses,
        "routes": results,
        "native": native,
        "rules": {name: {"rules": spec[0], "target": spec[1], "control": spec[2],
                         **compare(rules["MailDev"].get(name), rules["OwlMail"].get(name))}
                  for name, spec in RULES.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owlmail", type=Path, required=True)
    parser.add_argument("--maildev", type=Path, default=HERE / "node_modules" / "maildev")
    parser.add_argument("--report", type=Path, help="write a new sanitized snapshot for review")
    opts = parser.parse_args()
    opts.owlmail, opts.maildev = opts.owlmail.resolve(), opts.maildev.resolve()
    rows = {name: {key: {} for key in ROUTES} for name in ("MailDev", "OwlMail")}
    rules = {name: {} for name in rows}
    native = {}
    statuses = {}
    controls = {}
    error = None
    expected = json.loads(EXPECTED.read_text())
    build = source_id()
    try:
        disabled(opts, statuses)
        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks = [pool.submit(exercise, product, opts, rows[product], rules[product], native,
                                 controls if product == "OwlMail" else None)
                     for product in rows]
            for task in tasks:
                task.result()
    except Exception as exc:
        error = exc
    actual = snapshot(rows, rules, native, statuses, expected, error is not None)
    actual["facade_controls"] = controls
    require(source_id() == build, "source inputs changed during the test")
    success = verify(actual, expected)
    report = json.dumps(actual, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
    if opts.report:
        with opts.report.open("x", encoding="utf-8") as out:
            out.write(report)
    if error is not None:
        raise error
    require(success, "new difference in routes, facade controls, native checks or rules")


if __name__ == "__main__":
    main()
