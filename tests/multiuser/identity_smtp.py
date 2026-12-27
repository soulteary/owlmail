"""Authenticated delivery in the private candidate lab, without an HTTP test hook."""
import json
from http.client import HTTPConnection
import smtplib
import ssl
import sys

settings = json.load(sys.stdin)
context = ssl.create_default_context(cadata=settings["ca"])
deliveries = {
    "past": [("a", "past-a"), ("b", "past-b")],
    "future": [("a", "future-a"), ("b", "future-b")],
    "block": [("new", "past-new")],
    "reassign": [("new", "future-new"), ("a", "reassigned")],
}[sys.argv[1]]
endpoints = {"explicit": ("owlmail", 1465, 8080), "verified": ("owlmail-verified", 1466, 8081)}
for policy in settings["policies"]:
    host, port, web = endpoints[policy]
    connection = HTTPConnection(host, web, timeout=10)
    try:
        connection.request("GET", "/api/v1/emails")
        if connection.getresponse().status != 401:
            raise RuntimeError("direct request did not require trusted identity")
    finally:
        connection.close()
    for user, label in deliveries:
        to = user + "@example.test"
        with smtplib.SMTP_SSL(host, port, context=context, timeout=10, local_hostname="lab.example.test") as smtp:
            smtp.login("gorge", settings["password"])
            body = f"From: sender@example.test\r\nTo: {to}\r\nSubject: {label}\r\n\r\nU1 test message\r\n"
            if smtp.sendmail("sender@example.test", [to], body):
                raise RuntimeError("test message was rejected")
