#!/usr/bin/env python3
"""T17.2. Extra checks for the pinned SIM-01 CLI pair in a disposable local lab."""
import argparse
import json
import os
from pathlib import Path
import shutil
import smtplib
import subprocess
import sys

import context19
import lab
from lab import require
import loopback
from verify import manifest


def _doctor(binary, root, *failures, **options):
    before = manifest(root)
    args = lab.command(binary, root, **options)
    proc = subprocess.run([binary, "doctor", *args[1:]], cwd=root, env=lab.environment(root),
                          capture_output=True, timeout=10)
    report = json.loads(proc.stdout)
    failed = [c["name"] for c in report["checks"] if c["status"] == "fail"]
    for key in ("multiuser_authority", "multiuser_claim_policy"):
        states = [c["status"] for c in report["checks"] if c["name"] == key]
        require(states == ["fail" if key in failures else "pass"], "Missing diagnostic check")
    require(proc.returncode == int(bool(failures)) and report["ready"] is (not failures)
            and sorted(failed) == sorted(failures)
            and before == manifest(root), "Unexpected diagnostic result or storage change")


def _separation(binary, root, single):
    # Use real standalone mail. The multiuser store already has a valid control
    # database so the second check reaches the directory marker validation.
    password = lab.prepare(single, mode="standalone")
    with lab.running(binary, single, password) as client:
        with smtplib.SMTP(lab.HOST, client.smtp, timeout=8) as conn:
            conn.starttls(context=client.tls)
            require(not conn.sendmail("sender@example.test", ["reader@example.test"],
                                      b"Subject: Standalone\r\n\r\nExample\r\n"), "No standalone mail")
    require(any((single / "mail").rglob("*.eml")) and any((root / "mail").rglob("*.eml")),
            "Need nonempty directories")
    before = (manifest(root / "mail"), manifest(single / "mail"))
    lab.reject(binary, single, "standalone", "multiuser mail directory cannot be opened in standalone mode",
               **{"mail-directory": root / "mail"})
    lab.reject(binary, root, "multiuser", "isolated storage requires an empty directory or an explicit migration",
               **{"mail-directory": single / "mail"})
    require(before == (manifest(root / "mail"), manifest(single / "mail")), "Mail changed after refusal")


def _timeout(client, chrome, browser_dir, home):
    require(type(client.web) is int and 0 < client.web < 65536, "Expected temporary web port")
    home.mkdir(mode=0o700)
    env = lab.environment(home)
    env.update(CHROME_BIN=str(chrome.resolve(strict=True)),
               NODE_PATH=str((browser_dir / "node_modules").resolve(strict=True)))
    runner = Path(__file__).with_suffix(".cjs").resolve()
    result = subprocess.run(["node", runner, str(client.web)], cwd=home, env=env,
                            capture_output=True, timeout=60, check=True)
    item = json.loads(result.stdout)
    delay = item["wait_ms"]
    require(type(delay) is int and 9000 <= delay <= 20000
            and item == dict(wait_ms=delay, cleared=True, switched=True, recovered=True)
            and all(item[k] is True for k in ("cleared", "switched", "recovered")), "Incomplete browser timeout")
    return item


def exercise(candidate, gated, chrome=None, browser_dir=None):
    """Only execute the reviewed programs after matching both native hashes."""
    context19.load()
    with loopback.programs(candidate, gated) as (scratch, platform, pins):
        binary = scratch / "candidate"
        root = scratch / "personal"
        password = lab.prepare(root, **{"claim-policy": "explicit-history", "pending-cleanup-interval": "1h"})
        browser = None
        with lab.running(binary, root, password) as client:
            for user in ("a", "b"):
                client.mailbox(user, [])
                client.deliver([user], "SIM-Timeout-" + user)
                client.mailbox(user, ["SIM-Timeout-" + user])
            if chrome is not None:
                browser = _timeout(client, chrome, browser_dir, scratch / "profile")
        _doctor(binary, root)
        _doctor(binary, root, "configuration", "multiuser_claim_policy", **{"claim-policy": "verified-email"})
        lost = scratch / "lost"
        shutil.copytree(root, lost, ignore=shutil.ignore_patterns("control.sqlite*"))
        _doctor(binary, lost, "multiuser_authority")
        require(not (lost / "control/control.sqlite").exists(), "Lost authority recreated")
        _separation(binary, root, scratch / "standalone")
        with lab.running(binary, root, password) as client:
            for user in ("a", "b"):
                client.mailbox(user, ["SIM-Timeout-" + user])
    return dict(kind="mock", task="T17.2", run_ref="SIM-01", platform=platform, sha256=pins,
                doctor_read_only=["valid", "unapproved_policy", "missing_authority"], browser_timeout=browser,
                cross_mode_refusals=2, existing_mail_unchanged=True, restart_matches=True, temporary_data_removed=True,
                target_tested=False, pilot_approved=False, release_approved=False, public_gate="keep_closed")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--gated", type=Path, required=True)
    parser.add_argument("--chrome", type=Path)
    parser.add_argument("--browser-dir", type=Path, default=context19.REPO / "tests/browser")
    args = parser.parse_args(argv)
    try:
        report = exercise(args.candidate, args.gated, args.chrome, args.browser_dir)
    except Exception:
        print("SIM-01 CLI or browser check failed. Recheck local prerequisites.", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main(sys.argv[1:]))
