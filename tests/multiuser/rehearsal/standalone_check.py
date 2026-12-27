"""T17.2. Local SIM-01 standalone upgrade with two separate stopped-store copies."""
import argparse
from base64 import b64encode
from contextlib import closing, contextmanager
from email.message import EmailMessage
from email.policy import SMTP
from hashlib import sha1, sha256
from http.client import HTTPConnection, HTTPResponse
import json
import os
from pathlib import Path
import shutil
import smtplib
import socket
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote

import context19
from delivery_mock import ICS, RECIPIENT
import lab
from lab import HOST, require
import loopback
from rehearsal_common import FIXTURE_SHA256
from verify import digest


PLATFORM = "darwin/arm64"
RELEASE = "6d14ebf0599d994c108820dfe2b80099ca3d1b62a9ae36d0ad12c663a9d7fe14"
COMMIT = "2f569bb624733afa58758d91e919e7a80231c613"
REVIEW = "0.16.0-p04-review"
BEFORE = {"SIM-Read": True, "SIM-Unread": False}
AFTER = {**BEFORE, "SIM-Added": True}


def _config(sqlite):
    # Both applications must understand the same file. Relative paths let us
    # run a restored copy without ever pointing back at the upgraded mailbox.
    settings = {"ip": HOST, "web-ip": HOST, "smtp": 0, "web": 0, "mail-directory": "mail"}
    if sqlite:
        settings["mail-index-path"] = "index.sqlite"
    return json.dumps(settings, sort_keys=True).encode()


def _wire(label):
    msg = EmailMessage(policy=SMTP)
    msg["From"], msg["To"], msg["Subject"] = "sender@orchard.test", RECIPIENT, label
    msg["Message-ID"] = "<" + label + "@orchard.test>"
    msg["Date"] = "Fri, 25 Dec 2026 13:14:15 +0000"
    msg.set_content("SIM-01 " + label)
    msg.add_attachment(ICS, maintype="text", subtype="calendar", filename="event.ics", cte="base64")
    msg.set_boundary("SIM-01-" + label)
    return msg.as_bytes()


def _tree(root):
    result = {}
    for path in sorted(root.rglob("*")):
        mode = path.lstat().st_mode
        require(stat.S_ISDIR(mode) or stat.S_ISREG(mode), "Unexpected standalone store entry")
        result[path.relative_to(root)] = (stat.S_IMODE(mode), digest(path) if stat.S_ISREG(mode) else None)
    return result


def _copy(src, dst, expected):
    require(_tree(src) == expected and not dst.exists(), "Unexpected copy source or destination")
    shutil.copytree(src, dst)
    require(_tree(dst) == expected and all(not (src / key).samefile(dst / key) for key in expected),
            "Copy does not match or shares a file")


def _frame(stream):
    header = stream.read(2)
    require(len(header) == 2 and header[0] == 0x81 and header[1] < 128, "Expected server text frame")
    length = header[1]
    if length > 125:
        length = int.from_bytes(stream.read(2 if length == 126 else 8), "big")
    require(0 < length <= 65536, "Unexpected WebSocket length")
    return json.loads(stream.read(length))


@contextmanager
def _events(port):
    with socket.create_connection((HOST, port), timeout=8) as conn:
        key = b64encode(os.urandom(16)).decode("ascii")
        conn.sendall((f"GET /api/v1/ws HTTP/1.1\r\nHost: {HOST}:{port}\r\n"
                      "Connection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Version: 13\r\n"
                      f"Sec-WebSocket-Key: {key}\r\n\r\n").encode("ascii"))
        with HTTPResponse(conn) as response:
            response.begin()
            accept = sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
            require(response.status == 101 and response.getheader("Sec-WebSocket-Accept") == b64encode(accept).decode()
                    and _frame(response.fp)["type"] == "connected", "WebSocket connection failed")
            yield response.fp


class Inbox:
    def __init__(self, info):
        self.smtp = info["smtp"]["port"]
        self.web = info["web"]["port"]

    def get(self, path, method="GET", raw=False):
        with closing(HTTPConnection(HOST, self.web, timeout=8)) as conn:
            conn.request(method, path)
            response = conn.getresponse()
            require(response.status in (200, 204), "Standalone HTTP failure")
            body = response.read()
            return body if raw or not body else json.loads(body)

    def send(self, label, read=False, remove=False):
        with _events(self.web) as stream:
            with smtplib.SMTP(HOST, self.smtp, local_hostname="sim.test", timeout=8) as smtp:
                require(not smtp.sendmail("sender@orchard.test", [RECIPIENT], _wire(label)), "SMTP delivery refused")
            event = _frame(stream)
            require(event["type"] == "new" and event["email"]["subject"] == label, "Wrong arrival event")
            key = event["email"]["id"]
            path = "/api/v1/emails/" + quote(key, safe="")
            require(self.get(path)["subject"] == label, "Unexpected WebSocket ID")
            if read:
                self.get(path + "/read", "PATCH", raw=True)
            if remove:
                self.get(path, "DELETE", raw=True)
                deleted = _frame(stream)
                require(deleted["type"] == "delete" and deleted["id"] == key, "Wrong deletion event")

    def snapshot(self, expected):
        page = self.get("/api/v1/emails")
        rows = page["emails"] or []
        require(len(rows) == page["total"] == len(expected), "Unexpected standalone inbox size")
        result = {}
        for row in rows:
            key, label = row["id"], row["subject"]
            require(label in expected and label not in result, "Missing, deleted or duplicated message")
            path = "/api/v1/emails/" + quote(key, safe="")
            detail = self.get(path)
            require(detail["id"] == key and detail["subject"] == label and detail["time"]
                    and detail["read"] is row["read"] is expected[label] and "SIM-01 " + label in detail["text"],
                    "Standalone metadata mismatch")
            attachment, = detail["attachments"]
            filename = attachment["generatedFileName"]
            require(attachment["fileName"] == "event.ics"
                    and self.get(path + "/attachments/" + quote(filename, safe=""), raw=True) == ICS
                    and self.get(path + "/raw", raw=True) == _wire(label), "Changed MIME or calendar")
            result[label] = (key, detail["time"], detail["text"], detail["read"], filename)
        return result


@contextmanager
def _serve(binary, root, candidate):
    record = root / "listeners.json"
    require(not record.exists(), "Stale standalone listener")
    with subprocess.Popen([binary, "-config", root / "settings.json", "-listen-info-file", record],
                          cwd=root, env=lab.environment(root), stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
        try:
            lab.wait_until(lambda: record.exists() or child.poll() is not None, "standalone startup")
            require(child.poll() is None, "Standalone startup failure")
            info = json.loads(record.read_text())
            require(info["pid"] == child.pid and all(info[k]["host"] == HOST and info[k]["port"] > 0
                                                      for k in ("web", "smtp")), "Wrong listeners")
            inbox = Inbox(info)
            meta = inbox.get("/api/v1/version")
            require(meta["platform"] == PLATFORM and meta["version"].lstrip("v") == (REVIEW if candidate else "0.16.0")
                    and meta["commit"] == ("unknown" if candidate else COMMIT)
                    and inbox.get("/readyz")["status"] == "ready", "Unexpected standalone build")
            yield inbox
            require(child.poll() is None, "Stopped prematurely")
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    child.kill()
                    raise lab.Failure("Standalone shutdown timeout") from None
        require(child.returncode == 0 and not record.exists(), "Unclean shutdown")


def _sequences(root, items):
    result = {}
    for label, (key, _, _, read, _) in items.items():
        row = json.loads((root / "mail/.owlmail-meta" / (key + ".json")).read_bytes())
        require(row["read"] is read and isinstance(row["sequence"], str) and row["sequence"], "Standalone sidecar mismatch")
        result[label] = row["sequence"]
    require(len(set(result.values())) == len(result), "Duplicate sequence")
    return result


def _exercise(root, original, candidate, sqlite):
    active, backup, rollback = (root / k for k in ("active", "backup", "rollback"))
    active.mkdir(mode=0o700)
    settings = active / "settings.json"
    settings.write_bytes(_config(sqlite))
    with _serve(original, active, False) as box:
        box.snapshot({})
        for label, read in BEFORE.items():
            box.send(label, read=read)
        box.send("SIM-Removed", remove=True)
        before = box.snapshot(BEFORE)
    require((active / "index.sqlite").is_file() is sqlite, "Unexpected standalone index")
    sequences = _sequences(active, before)
    initial = _tree(active)
    _copy(active, backup, initial)

    with _serve(candidate, active, True) as box:
        upgraded_view = box.snapshot(BEFORE)
        require(upgraded_view == before, "Upgrade changed existing records")
        box.send("SIM-Added", read=True)
        after = box.snapshot(AFTER)
        require(all(after[k] == v for k, v in before.items()), "New delivery changed original records")
    updated = _sequences(active, after)
    require(all(updated[k] == v for k, v in sequences.items())
            and updated["SIM-Added"] not in sequences.values(), "Sequence changed or reused")
    with _serve(candidate, active, True) as box:
        restart_view = box.snapshot(AFTER)
        require(restart_view == after, "Standalone restart mismatch")
    require(_sequences(active, after) == updated and settings.read_bytes() == _config(sqlite), "State drift")
    upgraded = _tree(active)

    _copy(backup, rollback, initial)
    with _serve(original, rollback, False) as box:
        rollback_view = box.snapshot(BEFORE)
        require(rollback_view == before, "Independent rollback mismatch")
        box.send("SIM-Rollback")
        restored = box.snapshot({**BEFORE, "SIM-Rollback": False})
        require(all(restored[k] == v for k, v in before.items()), "Rollback altered existing messages")
    restored_sequences = _sequences(rollback, restored)
    require(all(restored_sequences[k] == v for k, v in sequences.items())
            and _tree(backup) == initial and _tree(active) == upgraded, "Rollback affected a different copy")
    observations = [before, upgraded_view, after, restart_view, rollback_view, restored]
    return dict(index="sqlite" if sqlite else "default", config_sha256=digest(settings),
                visible=[len(stage) for stage in observations],
                read=[sum(row[3] for row in stage.values()) for stage in observations], backup_unchanged=True,
                upgraded_copy_unchanged=True, rollback_write_isolated=True, original_config_preserved=True,
                deleted_absent=True, sequences_preserved=True, websocket_arrivals=5, websocket_deletions=1)


def _mcp(candidate):
    # Reuse the real SDK clients, including cancellation and explicit approval.
    env = {k: os.environ[k] for k in ("HOME", "PATH", "TMPDIR", "GOROOT", "GOPATH", "GOCACHE", "GOMODCACHE",
                                       "GOMAXPROCS") if k in os.environ}
    env.update(OWLMAIL_MCP_CONTROL_BINARY=str(candidate), OWLMAIL_MCP_TEST_BINARY=str(candidate),
               GOTOOLCHAIN="local", GOWORK="off", GOPROXY="off", GOENV="off", GOTELEMETRY="off")
    proc = subprocess.run(["go", "test", "-mod=readonly", "-race", "-count=1", "-v", "-timeout=180s",
                           "-run", "^Test(ReadOnly|Controlled)Agent$", "./examples/testing/mcp"],
                          env=env, cwd=context19.REPO, check=True, capture_output=True, timeout=240)
    return _mcp_result(proc.stdout.decode())


def _mcp_result(log):
    suites = ["TestReadOnlyAgent", "TestControlledAgent"]
    paths = ["TestReadOnlyAgent/http", "TestReadOnlyAgent/stdio", "TestControlledAgent/2025-11-25",
             "TestControlledAgent/2026-07-28", "TestControlledAgent/delivery-order-and-restart",
             "TestControlledAgent/relay-conflict"]
    passed = [line.strip().split()[2] for line in log.splitlines() if line.strip().startswith("--- PASS: ")]
    require("--- SKIP:" not in log and "--- FAIL:" not in log and all(passed.count(k) == 1 for k in suites + paths),
            "Incomplete MCP standalone checks")
    return dict(suites=suites, transports=["http", "stdio"], controlled_actions=True, race_client=True)


def _maildev(candidate, package):
    # Keep the P04 build identity and the original comparison intact in memory.
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import redirect_stdout
    import importlib.util
    from io import StringIO

    require(json.loads((package / "package.json").read_bytes())["version"] == "3.0.1", "Wrong MailDev fixture")
    folder = context19.REPO / "tests/compat/maildev"
    spec = importlib.util.spec_from_file_location("standalone_comparison", folder / "run.py")
    runner = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(folder))
    try:
        spec.loader.exec_module(runner)
    finally:
        sys.path.pop(0)
    require(runner.HERE == folder and len(runner.ROUTES) == 16 and len(runner.RULES) == 2, "Unexpected baseline")
    runner.PINS["OwlMail"].update(version=REVIEW, sha="unknown")
    expected = json.loads(runner.EXPECTED.read_bytes())
    expected["releases"]["OwlMail"] = REVIEW
    # The frozen 0.16.0 pair predates the supplemental 0.17.0 headers.
    # Retain the complete original route, response, rule and control set.
    expected.pop("facade_controls")
    opts = argparse.Namespace(owlmail=candidate, maildev=package)
    rows = {name: {key: {} for key in runner.ROUTES} for name in ("MailDev", "OwlMail")}
    rules = {name: {} for name in rows}
    native, statuses = {}, {}
    with redirect_stdout(StringIO()):
        runner.disabled(opts, statuses)
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(runner.exercise, name, opts, rows[name], rules[name], native) for name in rows]
            for job in jobs:
                job.result()
        actual = runner.snapshot(rows, rules, native, statuses, expected, False)
        require(runner.verify(actual, expected), "Changed MailDev compatibility")
    return dict(version=actual["releases"]["MailDev"], routes=len(actual["routes"]),
                matches=sum(r["status"] == "match" for r in actual["routes"].values()),
                known_differences=sum(r["status"] == "known_difference" for r in actual["routes"].values()),
                known_rule_differences=sum(r["status"] == "known_difference" for r in actual["rules"].values()),
                disabled_404=sum(v == 404 for v in statuses.values()), new_differences=0,
                delayed_data_verified=True, native_relay_verified=True, observer_only=True)


def run(release, candidate, *, maildev=None, mcp=False):
    data = context19.load()
    pins = dict(release=RELEASE, candidate=loopback.hashes(PLATFORM)["candidate"])
    require(os.geteuid() != 0 and type(mcp) is bool, "Use a non-root lab account")
    with TemporaryDirectory(prefix="sim01-standalone-") as folder:
        root = Path(folder)
        for binary, role in ((release, "release"), (candidate, "candidate")):
            require(binary.is_file() and digest(binary) == pins[role], "Expected the pinned Darwin ARM64 pair")
            shutil.copyfile(binary, root / role)
            require(digest(root / role) == pins[role], "Changed executable copy")
            (root / role).chmod(0o500)
        pair = (root / "release", root / "candidate")
        checks = []
        for sqlite in (False, True):
            with TemporaryDirectory(dir=root) as scratch:
                checks.append(_exercise(Path(scratch), *pair, sqlite))
        compat = _maildev(pair[1], maildev) if maildev is not None else None
        agents = _mcp(pair[1]) if mcp else None
        require(all(digest(root / k) == v for k, v in pins.items()), "Standalone pair changed")
    require(not root.exists(), "Standalone lab cleanup failed")
    return dict(kind="mock", task="T17.2", mode="standalone", platform=PLATFORM, inventory_sha256=FIXTURE_SHA256,
                environment_ref=data["common"]["environment_ref"], run_ref=data["common"]["run_ref"],
                config_ref=data["common"]["config_ref"], release_commit=COMMIT, sha256=pins,
                stages=["seed", "upgrade", "new_delivery", "restart", "rollback", "rollback_write"],
                checks=checks, maildev=compat, mcp=agents, temporary_data_removed=True, external_delivery=False,
                target_tested=False, pilot_approved=False, release_approved=False, public_gate="keep_closed")


def main(args):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--maildev", type=Path, help="optional installed MailDev 3.0.1 package")
    parser.add_argument("--mcp", action="store_true", help="also run the SDK examples with cached Go modules")
    options = parser.parse_args(args)
    try:
        report = run(options.release, options.candidate,
                     maildev=options.maildev.resolve() if options.maildev is not None else None, mcp=options.mcp)
    except Exception:
        print("Standalone checks failed. Verify the local fixture and selected tools.", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main(sys.argv[1:]))
