#!/usr/bin/env python3
"""Exercise a supplied candidate using isolated loopback mailboxes and a fresh browser profile."""
import argparse
import hashlib
import json
import os
import secrets
import select
import smtplib
import ssl
import subprocess as sp
import tempfile
import time
from contextlib import ExitStack
from email.message import EmailMessage
from pathlib import Path

HOST = "127.0.0.1"
HERE = Path(__file__).resolve().parent


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def wait_file(proc, path):
    for _ in range(300):
        if proc.poll() is not None:
            raise RuntimeError("isolated child exited before startup")
        if path.is_file() and path.stat().st_size:
            return path.read_text()
        time.sleep(0.1)
    raise RuntimeError("isolated child startup timeout")


def inbox(stack, binary, work, extra=()):
    work.mkdir(mode=0o700)
    info = work / "listen.json"
    proc = sp.Popen([binary, "-ip", HOST, "-web-ip", HOST, "-smtp", "0", "-web", "0",
                     "-mail-directory", work / "mail", "-listen-info-file", info, *extra],
                    env={"HOME": str(work)}, cwd=work, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    stack.callback(stop, proc)
    bound = json.loads(wait_file(proc, info))
    if bound["pid"] != proc.pid or any(bound[key]["host"] != HOST for key in ("smtp", "web")):
        raise RuntimeError("unexpected listener owner")
    return bound["web"]["port"], bound["smtp"]["port"]


def deliver(smtp, user, subject, tls, password):
    mail = EmailMessage()
    mail["From"] = "sender@example.test"
    mail["To"] = user + "@example.test"
    mail["Subject"] = subject
    mail.set_content(f"Synthetic body {subject}")
    with smtplib.SMTP(HOST, smtp, timeout=10) as server:
        if tls:
            server.starttls(context=tls)
            server.login("browser", password)
        if server.send_message(mail):
            raise RuntimeError("synthetic SMTP delivery failed")


def run(args, root, stack):
    binary = args.binary.resolve(strict=True)
    chrome = args.chrome.resolve(strict=True)
    print("Candidate SHA-256", hashlib.sha256(binary.read_bytes()).hexdigest(), flush=True)
    cert, key, accounts = (root / name for name in ("smtp.crt", "smtp.key", "accounts.yml"))
    sp.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj",
            "/CN=localhost", "-addext", "subjectAltName=IP:" + HOST, "-out", cert, "-keyout", key],
           check=True, timeout=20, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    tls = ssl.create_default_context(cafile=str(cert))
    password = secrets.token_hex(24)
    encrypted = sp.check_output(["htpasswd", "-niBC", "10", "browser"], input=password + "\n",
                                text=True, timeout=8).strip().split(":", 1)[1]
    accounts.write_text("version: 1\naccounts:\n  - id: browser\n    username: browser\n"
                        f"    password-hash: {encrypted}\n    namespace: main\n    enabled: true\n"
                        "    allowed-domains: [example.test]\n")
    accounts.chmod(0o600)
    web, smtp = inbox(stack, binary, root / "personal", [
        "-mode", "multiuser", "-control-database", root / "control.sqlite",
        "-identity-trusted-proxies", HOST + "/32", "-claim-policy",
        "explicit-history" if args.explicit_only else "verified-email",
        "-system-smtp-accounts-file", accounts, "-recipient-allowed-domains", "example.test",
        "-tls", "-smtp-auth-require-tls", "-tls-cert", cert, "-tls-key", key, "-smtps-port", "0"])
    standalone, simple_smtp = inbox(stack, binary, root / "single")

    # Playwright's default focus emulation cannot prove a real tab switch.
    profile = root / "profile"
    native = sp.Popen([chrome, "--user-data-dir=" + str(profile), "--remote-debugging-address=" + HOST,
                       "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check",
                       "--disable-background-networking", "--disable-component-update", "--no-proxy-server",
                       "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "about:blank"],
                      stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    stack.callback(stop, native)
    cdp = int(wait_file(native, profile / "DevToolsActivePort").splitlines()[0])
    proc = sp.Popen(["node", HERE / "check.cjs", str(cdp), str(web), str(standalone),
                     "validation" if args.validation_failures else "all",
                     "explicit-history" if args.explicit_only else "verified-email"],
                    env=dict(os.environ, NODE_PATH=str(args.browser_dir.resolve() / "node_modules")),
                    stdin=sp.PIPE, stdout=sp.PIPE, bufsize=0)
    stack.callback(stop, proc)
    # The browser can request only these fixed synthetic deliveries. It never
    # receives the SMTP credential or a way to choose an arbitrary endpoint.
    samples = {"single": "reader", "first": "alice", "second": "alice",
               "hidden": "alice", "retry": "alice", "other": "bob"}
    while select.select([proc.stdout], [], [], 100)[0]:
        message = proc.stdout.readline().decode().strip()
        if not message:
            if proc.wait(timeout=10):
                raise RuntimeError("browser checks failed")
            return
        if message.startswith("send "):
            label = message[5:]
            if label == "single":
                deliver(simple_smtp, "reader", label, None, None)
            else:
                deliver(smtp, samples[label], label, tls, password)
            proc.stdin.write(b"ok\n")
            proc.stdin.flush()
        else:
            print(message, flush=True)
    raise RuntimeError("browser check timeout")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--explicit-only", action="store_true", help="bind each user before delivery")
    parser.add_argument("--validation-failures", action="store_true",
                        help="run only identity changes with interrupted requests")
    parser.add_argument("--browser-dir", type=Path, default=Path("tests/browser"))
    with tempfile.TemporaryDirectory(prefix="owlmail-ui-") as folder, ExitStack() as cleanup:
        run(parser.parse_args(), Path(folder), cleanup)
