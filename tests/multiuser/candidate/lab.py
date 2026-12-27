"""Disposable loopback harness for the two separately supplied OwlMail executables."""
import contextlib
import json
import os
from pathlib import Path
import secrets
import smtplib
import ssl
import subprocess
import time
from email.message import EmailMessage
from email.policy import SMTP
from http.client import HTTPConnection

HOST = "127.0.0.1"
REPO = Path(__file__).resolve().parents[3]
DOMAIN = "@example.test"
ATTACHMENT = b"U3 local invitation\x00\xff\r\n"


class Failure(Exception):
    """All diagnostics must be safe to retain in an acceptance log."""


def require(condition, reason):
    if not condition:
        raise Failure(reason)


def wait_until(predicate, description, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.1)
    raise Failure("timeout: " + description)


def prepare(directory, **overrides):
    directory.mkdir(mode=0o700)
    for name in ("control", "mail", "config"):
        (directory / name).mkdir(mode=0o700)
    config = directory / "config"
    password = secrets.token_hex(24)
    hashed = subprocess.run(["htpasswd", "-niBC", "10", "gorge"], input=password + "\n",
                            text=True, capture_output=True, check=True, timeout=10).stdout
    accounts = (REPO / "examples/multiuser/accounts.yaml.example").read_text()
    (config / "accounts.yaml").write_text(accounts.replace("REPLACE_WITH_BCRYPT_HASH", hashed.strip().split(":", 1)[1]))
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                    "-nodes", "-days", "2", "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:" + HOST,
                    "-addext", "extendedKeyUsage=serverAuth", "-keyout", config / "key.pem",
                    "-out", config / "cert.pem"], capture_output=True, check=True, timeout=15)
    settings = {
        "mode": "multiuser", "claim-policy": "verified-email",
        "identity-namespace": "main", "identity-trusted-proxies": HOST + "/32",
        "identity-subject-header": "X-Auth-User", "identity-email-header": "X-Auth-Email",
        "identity-verified-header": "X-Auth-Email-Verified", "recipient-allowed-domains": "example.test",
        "ip": HOST, "smtp": 0, "web-ip": HOST, "web": 0, "smtps-port": 0,
        "tls": True, "smtp-auth-require-tls": True,
        "pending-retention-days": 1, "pending-empty-retention-hours": 1,
        "pending-cleanup-interval": "1s",
    }
    (config / "settings.json").write_text(json.dumps({**settings, **overrides}))
    return password


def command(binary, root, **overrides):
    # Absolute paths are generated at launch so restored settings never refer
    # to the original installation or its private listener discovery record.
    options = {
        "config": root / "config/settings.json", "control-database": root / "control/control.sqlite",
        "mail-directory": root / "mail", "system-smtp-accounts-file": root / "config/accounts.yaml",
        "tls-cert": root / "config/cert.pem", "tls-key": root / "config/key.pem",
        "listen-info-file": root / "listeners.json",
    }
    options.update(overrides)
    return [binary, *(f"-{key}={value}" for key, value in options.items())]


def environment(root):
    # In particular do not inherit any OWLMAIL_* or provider configuration.
    return {"HOME": str(root), "TMPDIR": str(root), "PATH": os.environ["PATH"]}


def reject(binary, root, label, reason, **overrides):
    try:
        result = subprocess.run(command(binary, root, **overrides), cwd=root, env=environment(root),
                                capture_output=True, timeout=8)
    except subprocess.TimeoutExpired:
        raise Failure(label + " did not refuse startup") from None
    logs = (result.stdout + result.stderr).decode(errors="replace").lower()
    require(result.returncode == 1 and reason.lower() in logs, label + " did not report the expected startup refusal")
    require(not (root / "listeners.json").exists(), label + " published listeners")


@contextlib.contextmanager
def running(binary, root, password, *, smtps_port=None):
    info = root / "listeners.json"
    require(not info.exists(), "stale listener record")
    proc = subprocess.Popen(command(binary, root), cwd=root, env=environment(root),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        def published():
            require(proc.poll() is None, "candidate exited before publishing listeners")
            return info.exists()
        wait_until(published, "listener publication")
        record = json.loads(info.read_text())
        require(record["pid"] == proc.pid and all(record[s]["host"] == HOST for s in ("web", "smtp")),
                "unexpected listener binding")
        client = Client(record, root, password)
        if smtps_port is None:
            require("smtps" not in record, "unexpected SMTPS listener")
        else:
            endpoint = record.get("smtps", {})
            require(endpoint.get("host") == HOST and endpoint.get("port") == smtps_port
                    and smtps_port not in (client.smtp, client.web), "unexpected SMTPS binding")
            client.smtps = smtps_port
        yield client
        require(proc.poll() is None, "candidate exited prematurely")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
                raise Failure("unclean shutdown") from None
    require(proc.returncode == 0 and not info.exists(), "unclean shutdown or stale listener record")


class Client:
    def __init__(self, record, root, password):
        self.web = record["web"]["port"]
        self.smtp = record["smtp"]["port"]
        self.password = password
        self.tls = ssl.create_default_context(cafile=str(root / "config/cert.pem"))
        self.seen = set()

    def http(self, method, path, user="a", *, status=200, body=None, alias=None, verified=True,
             absolute=False, **params):
        headers = {}
        if user:
            # Synthetic lab assertions from the only configured loopback peer.
            headers = {"X-Auth-User": "local-" + user, "X-Auth-Email": (alias or user) + DOMAIN,
                       "X-Auth-Email-Verified": str(verified).lower()}
        if body is not None:
            headers["Content-Type"] = "application/json"
        url = ("" if absolute else "/api/v1") + path.format(**params)
        conn = HTTPConnection(HOST, self.web, timeout=8)
        try:
            conn.request(method, url, None if body is None else json.dumps(body), headers)
            response = conn.getresponse()
            data = response.read()
            require(response.status == status, f"{method} {path} expected {status}, got {response.status}")
            if not absolute and status == 200:
                self.seen.add((method, path))
                if path not in ("/ready", "/health"):
                    require(response.getheader("X-OwlMail-Identity") and
                            response.getheader("Cache-Control") == "private, no-store", "missing identity/cache policy")
            return data
        finally:
            conn.close()

    def get(self, path, user="a", **kwargs):
        return json.loads(self.http("GET", path, user, **kwargs))

    def mailbox(self, user, expected, **kwargs):
        result = self.get("/emails", user, **kwargs)
        by_subject = {item["subject"]: item for item in result["emails"]}
        require(len(expected) == result["total"] == len(result["emails"]) and
                set(by_subject) == set(expected), "unexpected mailbox membership or duplicates")
        return by_subject

    def deliver(self, recipients, label, *, data=250, rcpt=250, attachment=None, run=None, plain=None):
        msg = EmailMessage(policy=SMTP)
        msg["From"] = "sender" + DOMAIN
        msg["To"] = ", ".join(recipient + DOMAIN for recipient in recipients)
        msg["Subject"] = label
        msg["Date"] = "Fri, 01 Jan 1999 12:00:00 +0000"  # Never authoritative retention time.
        if run:
            msg["X-OwlMail-Run-ID"] = run
        if plain is None:
            msg.set_content("Body " + label)
            msg.add_alternative("<p>Body " + label + "</p>", subtype="html")
        else:
            msg.set_content(plain, maintype="text", subtype="plain", cte="base64", params={"charset": "utf-8"})
        if attachment is not None:
            msg.add_attachment(attachment, maintype="application", subtype="octet-stream", filename="proof.bin")
        with smtplib.SMTP(HOST, self.smtp, timeout=8) as smtp:
            smtp.ehlo()
            require(smtp.has_extn("starttls") and not smtp.has_extn("auth"), "unexpected pre-TLS capabilities")
            smtp.starttls(context=self.tls)
            smtp.ehlo()
            smtp.login("gorge", self.password)
            require(smtp.mail(msg["From"])[0] == 250, "MAIL FROM rejected")
            for recipient in recipients:
                require(smtp.rcpt(recipient + DOMAIN)[0] == rcpt, "unexpected RCPT status")
            if rcpt == 250:
                require(smtp.data(msg.as_bytes())[0] == data, "unexpected DATA status")
