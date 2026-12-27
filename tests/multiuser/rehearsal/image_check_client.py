"""Local T17.2 client, run only in the isolated SIM-01 network namespace."""
from email.message import EmailMessage
from email.policy import SMTP
from http.client import HTTPConnection
import json
import smtplib
import ssl
import sys


HOST = "127.0.0.1"
ALIASES = {"a": "a2", "b": "a"}


def check(ok):
    if not ok:
        raise ValueError("Unexpected SIM-01 container response")


def read(user, path):
    headers = {"X-Auth-User": "local-" + user, "X-Auth-Email": ALIASES[user] + "@example.test",
               "X-Auth-Email-Verified": "true"}
    conn = HTTPConnection(HOST, 1080, timeout=8)
    try:
        conn.request("GET", "/api/v1/" + path, headers=headers)
        response = conn.getresponse()
        body = response.read()
        check(response.status == 200 and response.getheader("X-OwlMail-Identity")
              and response.getheader("Cache-Control") == "private, no-store")
        return body if path.endswith("/raw") else json.loads(body)
    finally:
        conn.close()


def message(n):
    mail = EmailMessage(policy=SMTP)
    mail["From"] = "sender@example.test"
    mail["To"] = "a@example.test"
    mail["Subject"] = "SIM-01-Image-" + str(n)
    mail.set_content("SIM-01 image delivery " + str(n))
    return mail


def boxes(count):
    for user in ALIASES:
        settings = read(user, "settings")
        row = read(user, "me/mailbox")
        check(settings["mode"] == "multiuser" and row["mailbox_state"] == "ready"
              and row["delivery_state"] == "bound" and row["history_state"] == "none")
        listing = read(user, "emails")
        expected = count if user == "b" else 0
        items = {item["subject"]: item for item in listing["emails"]}
        check(len(items) == len(listing["emails"]) == listing["total"] == expected)
        for i in range(1, expected + 1):
            mail = message(i)
            found = items[mail["Subject"]]
            check(found["read"] is False and read(user, "emails/" + found["id"] + "/raw") == mail.as_bytes())


def run(settings):
    count = settings["before"]
    check(count in (0, 1))
    boxes(count)
    mail = message(count + 1)
    tls = ssl.create_default_context(cadata=settings["certificate"])
    with smtplib.SMTP_SSL(HOST, 1465, context=tls, local_hostname="localhost", timeout=8) as smtp:
        check(smtp.login("gorge", settings["password"])[0] == 235)
        check(smtp.sendmail(mail["From"], [mail["To"]], mail.as_bytes()) == {})
    boxes(count + 1)
    return dict(before=count, first_user=0, second_user=count + 1, verified_bytes=count + 1)


if __name__ == "__main__":
    print(json.dumps(run(json.load(sys.stdin))))
