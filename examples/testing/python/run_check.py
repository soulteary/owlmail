"""Exercise cursor waits and scoped cleanup against a disposable OwlMail instance."""

import json
import os
import smtplib
import uuid
from email.message import EmailMessage
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener

API = os.getenv("TEST_MAIL_API", "http://127.0.0.1:1080").rstrip("/") + "/api/v1"
HTTP = build_opener(ProxyHandler({}))
SUBJECT = "Verify your account"


def api(method, path, body=None):
    request = Request(
        API + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with HTTP.open(request, timeout=15) as response:
        if response.status != 200:
            raise RuntimeError("Unexpected HTTP status")
        return json.load(response)


def send(recipient, run_id, marker):
    message = EmailMessage()
    message["From"] = "sender@example.test"
    message["To"] = recipient
    message["Subject"] = SUBJECT
    message["X-OwlMail-Run-ID"] = run_id
    message.set_content(f"Verification token: {marker}")
    host = os.getenv("TEST_SMTP_HOST", "127.0.0.1")
    port = int(os.getenv("TEST_SMTP_PORT", "1025"))
    with smtplib.SMTP(host, port, timeout=5) as smtp:
        smtp.send_message(message)


def wait(cursor, recipient, run_id, count=1, timeout=10):
    return api("POST", "/emails/wait", {
        "after": cursor, "recipient": recipient, "run_id": run_id,
        "count": count, "timeout_seconds": timeout,
    })


def check(email_id, marker):
    return api("POST", f"/emails/{quote(email_id, safe='')}/check", {
        "subject_contains": [SUBJECT],
        "text_contains": [marker],
        "attachment_count": 0,
    })["passed"]


def cleanup(run_id, email_id):
    result = api("DELETE", f"/test-runs/{run_id}/emails")
    if (result["failed"] != [] or result["more_possible"] is not False
            or result["deleted"] != [email_id] or result["run_id"] != run_id):
        raise SystemExit("Run cleanup was incomplete or removed unexpected mail")


def main():
    batch = uuid.uuid4().hex
    recipient = f"signup+{batch}@example.test"
    run_a, run_b = batch + "-a", batch + "-b"

    # Capture once before either delivery. Both messages can arrive before wait.
    cursor = api("GET", "/emails/cursor")["cursor"]
    send(recipient, run_a, "sample-a")
    send(recipient, run_b, "sample-b")
    ids = {}
    for run_id, marker in [(run_a, "sample-a"), (run_b, "sample-b")]:
        result = wait(cursor, recipient, run_id)
        if result["timed_out"] is not False or len(result["emails"]) != 1:
            raise SystemExit("Expected one delivery before the deadline")
        email = result["emails"][0]
        if email["run_id"] != run_id or not email["id"]:
            raise SystemExit("Wait returned the wrong run or a missing ID")
        ids[run_id] = email["id"]
        if check(email["id"], marker) is not True:
            raise SystemExit("Content check failed")

    # Both negative controls return HTTP 200, even the partial timeout.
    partial = wait(cursor, recipient, run_a, count=2, timeout=1)
    if (partial["timed_out"] is not True
            or [item["id"] for item in partial["emails"]] != [ids[run_a]]):
        raise SystemExit("Expected a timeout with only the first run's message")
    if check(ids[run_a], "sample-b") is not False:
        raise SystemExit("The wrong content unexpectedly passed")

    cleanup(run_a, ids[run_a])
    if check(ids[run_b], "sample-b") is not True:
        raise SystemExit("Cleaning the first run affected the second")
    cleanup(run_b, ids[run_b])
    print("PASS Python: scoped waits, partial timeout, checks and cleanup")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Never print the response, SMTP transcript or message body in CI.
        raise SystemExit(f"Run check failed ({type(error).__name__})") from None
