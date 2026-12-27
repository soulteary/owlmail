"""Run each SIM-01 lab in a fresh directory with the same pinned programs."""
from contextlib import contextmanager
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Callable
from urllib.parse import quote

import context19
import authority
import check
from copy_history import CopyHistory
import delivery
from delivery_mock import COPY, ICS
import identity
import lab
from lab import require
import reassignment
import recovery
from route_audit import RouteAudit
from verify import digest
import verify_history as history

P04 = {
    "darwin/arm64": "2cbe52be994c13f8343a056fa6ffcb4c2d3f72d7c61982a376a386849a6d70f0",
    "linux/arm64": "ccba401e8393ae447dbe4386762f68dcac4431aee5ca12764da956364eec5be8",
}


def hashes(target):
    require(target in P04 and set(P04.values()) == check.P04_LAB_HASHES, "Unexpected review platform")
    pair = check.read(check.HERE / "p02.v0.16.0.json")
    gated = pair["builds"]["gated"]["binaries"][target]["sha256"]
    require(gated in check.P02_HASHES, "Unknown comparison build")
    return dict(candidate=P04[target], gated=gated)


def doctor(binary, root):
    args = lab.command(binary, root)
    require(not (root / "listeners.json").exists(), "Expected a stopped restore")
    result = subprocess.run([binary, "doctor", *args[1:]], cwd=root, env=lab.environment(root),
                            capture_output=True, timeout=10, check=True)
    report = json.loads(result.stdout)
    require(report["ready"] is True and report["multiuser"] and any(
        item["name"] == "multiuser_authority" and item["status"] == "pass" for item in report["checks"]
    ), "Restored control failed read-only inspection")


def content(label, msg, copies):
    require(msg.get_all("Subject") == [label] and not any(p.defects for p in msg.walk()), "Invalid sample")
    if label == COPY:
        body = delivery.check_message(msg).body
    else:
        require(not msg.is_multipart() and msg.get_content_type() == "text/plain"
                and delivery.HEADER not in msg, "Unexpected delivery record")
        body = msg.get_payload(decode=True)
    require(sha256(body).hexdigest() == copies[label]["sha256"], "Sample content changed")


def sample(client, user, label):
    client.deliver([user], label, plain=("Mock content for " + label).encode())


def observe(client, root, ids, receipt, copies):
    """Compare private IDs in memory. Only stable SIM labels and counts leave the lab."""
    delivery.check_listener(client)
    require(history.views(client, 2, ("a2", "a")) == ids, "Restored personal copy changed")
    for label, key in ids.items():
        user = {"SIM-A": "a", "SIM-B": "b"}[copies[label]["reopened"]]
        opts = dict(user=user, alias="a2" if user == "a" else "a", id=key)
        wire = client.http("GET", "/emails/{id}/raw", **opts)
        require(wire == (root / "mail" / (key + ".eml")).read_bytes(), "Disk and API differ")
        content(label, BytesParser(policy=policy.default).parsebytes(wire), copies)
        if label == COPY:
            files = client.get("/emails/{id}", **opts)["attachments"]
            require(len(files) == 1 and files[0]["fileName"] == delivery.FILE, "Calendar missing")
            name = quote(files[0]["generatedFileName"], safe="")
            actual = client.http("GET", "/emails/{id}/attachments/{filename}", filename=name, **opts)
            require(actual == ICS, "Downloaded calendar changed")
    require(delivery.inspect(root) == receipt, "Upstream ledger changed after writeback")
    return dict(visible={"SIM-A": 2, "SIM-B": 2}, same_ids=True, cross_read_status=404,
                delivery_ref=receipt["record"]["delivery_id"], attempts=receipt["attempts"],
                copies=receipt["copies"], projection_revision=receipt["projection_revision"],
                ics_sha256=receipt["ics_sha256"], upstream_matches=True, smtps_ready=True)


@dataclass
class Installation:
    """Private, disposable bindings. Return only the sanitized observations to callers."""
    start: Callable
    restored: Callable
    reread: Callable
    diagnose: Callable
    verify_stopped: Callable
    ids: dict
    expected: dict
    observations: dict


def prepare_history(candidate, gated, root, reference, model, primary, *, limits=None):
    # Port zero disables implicit TLS. Save one temporary port in the configuration
    # and check the child PID and bound endpoints on every start, including recovery.
    with socket.socket() as sock:
        sock.bind((lab.HOST, 0))
        port = sock.getsockname()[1]
    password = lab.prepare(root, **{"claim-policy": "explicit-history", "pending-cleanup-interval": "1h",
                                   "smtps-port": port}, **(limits or {}))
    settings = authority.settings(root)
    lab.reject(gated, root, "normal gate", "multiuser mode is not available yet")
    lab.reject(candidate, root, "unapproved policy", "multiuser review requires claim-policy explicit-history",
               **{"claim-policy": "verified-email"})
    require(not (root / "control/control.sqlite").exists(), "Unexpected control initialization")
    copies = reference["copies"]

    def start(folder):
        require(authority.settings(folder) == settings, "Identity settings changed before startup")
        return lab.running(candidate, folder, password, smtps_port=port)

    ledger = CopyHistory(copies)
    routes = RouteAudit(candidate, root)
    views = {}

    def check(client, stage, visible):
        ledger.check(root, stage, visible)
        expected = primary["stages"][reassignment.STAGES[stage]]
        views[stage] = reassignment.access(client, ledger.ids(), expected,
                                          reassigned=stage in ("reassigned", "future", "restart"))

    with start(root) as client:
        for user in ("a", "b"):
            sample(client, user, "SIM-Past-" + user.upper())
        ledger.check(root, "pending", {})
        first = identity.live(client, root)
        check(client, "first_login", {})
        receipt = delivery.live(client, root)
        require(receipt == dict(model, transport=delivery.LOOPBACK), "Local delivery differs from offline model")
        first["after_delivery"] = identity.after_delivery(client, root)
        sample(client, "a", "SIM-Copy-A-01")
        old = history.views(client, 1)
        check(client, "bound", old)

    with start(root) as client:
        require(history.views(client, 1) == old and delivery.inspect(root) == receipt,
                "First restart changed the initial copies or writeback")
        check(client, "first_restart", old)

    routes.block()
    ledger.check(root, "blocked", old)
    with start(root) as client:
        blocked = reassignment.old_claims(client)
        for user in ("a", "b"):
            client.deliver([user], "blocked", rcpt=550)
        views["blocked"] = reassignment.access(client, ledger.ids(), primary["stages"]["new_mail_restart"])
        sample(client, "a2", "SIM-Past-A2")
        check(client, "pending_a2", old)
        rotation = reassignment.rotate(client)
        require(history.views(client, 1, ("a2", "a")) == old, "Rotation moved history")
        check(client, "rotated", old)

    routes.reassign()
    with start(root) as client:
        previous = reassignment.old_claims(client)
        current = reassignment.current(client)
        require(history.views(client, 1, ("a2", "a")) == old, "Reassignment moved history")
        check(client, "reassigned", old)
        client.deliver(["b"], "still-blocked", rcpt=550)
        sample(client, "a2", "SIM-Copy-A-02")
        sample(client, "a", "SIM-Copy-B-02")
        ids = history.views(client, 2, ("a2", "a"))
        require(old.items() <= ids.items(), "Earlier personal IDs changed")
        check(client, "future", ids)
        expected = observe(client, root, ids, receipt, copies)

    with start(root) as client:
        require(reassignment.current(client) == current, "Restart changed the new routes")
        client.deliver(["b"], "blocked-after-restart", rcpt=550)
        require(observe(client, root, ids, receipt, copies) == expected, "Original restart mismatch")
        check(client, "restart", ids)

    def inspect_stopped(folder):
        return history.inspect(folder, ids, copies, check_message=lambda label, msg: content(label, msg, copies))

    owners = inspect_stopped(root)
    record, audit = ledger.verify(root), routes.verify(root)
    reassignment.reconcile(primary, record, audit, views, receipt)

    def verify_stopped(folder):
        require(authority.settings(folder) == settings, "Restored identity settings changed")
        require(ledger.verify(folder) == record and routes.verify(folder) == audit,
                "Stored copy or operator evidence changed")

    def diagnose(folder):
        doctor(candidate, folder)
        require(inspect_stopped(folder) == owners, "Restored ownership changed")
        verify_stopped(folder)

    @contextmanager
    def restored(folder):
        with start(folder) as client:
            yield client
        verify_stopped(folder)

    def reread(client, folder):
        require(reassignment.current(client) == current, "Recovery changed the new routes")
        client.deliver(["b"], "blocked-after-restore", rcpt=550)
        require(reassignment.access(client, ledger.ids(), primary["stages"]["reassigned_restart"], reassigned=True)
                == views["restart"], "Recovery changed access")
        return observe(client, folder, ids, receipt, copies)

    result = dict(task="T02.2", kind="mock", claim_policy="explicit-history", history=record,
                  access=views, audit=audit, old_claims_blocked=blocked, old_claims_reassigned=previous,
                  rotation=rotation, current=current, blocked_rcpt_status=550, hidden_status=404,
                  verified_new_addresses_match=True, original_restart_matches=True,
                  target_tested=False,
                  pilot_approved=False, release_approved=False, public_gate="keep_closed")
    require(authority.settings(root) == settings, "Source identity settings changed")
    observations = {"settings_check": settings, "T02.1": first, "T02.2": result, "T16.1": receipt,
                    "route_audit": audit["actions"], "owners": owners, "bodies_verified": len(owners),
                    "isolated": list(owners.values()).count("isolated"),
                    "first_restart_matches": True, "gated_refused": True, "verified_email_refused": True}
    return Installation(start, restored, reread, diagnose, verify_stopped, ledger.ids(), expected, observations)


def exercise(candidate, gated, root, reference, model, primary):
    lab_run = prepare_history(candidate, gated, root, reference, model, primary)
    restore = recovery.live(root, lab_run.restored, lab_run.reread, lab_run.diagnose, expected=lab_run.expected)
    results = lab_run.observations
    require(restore["backup"]["ics_sha256"] == results["T16.1"]["ics_sha256"], "Calendar checkpoint mismatch")
    results["T02.2"]["recovery_matches"] = True
    results["T17.1"] = restore
    return results


@contextmanager
def programs(candidate, gated):
    require(platform.machine() in ("arm64", "aarch64"), "Requires a native ARM64 host")
    target = sys.platform + "/arm64"
    pinned = hashes(target)
    with TemporaryDirectory(prefix="sim01-", dir=os.environ.get("TMPDIR") or None) as directory:
        scratch = Path(directory).resolve()
        for role, source in (("candidate", candidate), ("gated", gated)):
            require(source.is_file(), "Missing program")
            path = scratch / role
            shutil.copyfile(source, path)
            require(digest(path) == pinned[role], "Unknown executable")
            path.chmod(0o500)
        yield scratch, target, pinned
        require(all(digest(scratch / role) == sha for role, sha in pinned.items()), "Executable changed")
    require(not scratch.exists(), "Temporary lab survived cleanup")


def run(candidate, gated, reference, model, primary):
    with programs(candidate, gated) as (scratch, target, pinned):
        result = exercise(scratch / "candidate", scratch / "gated", scratch / "run", reference, model, primary)
    return dict(result, platform=target, uid=os.getuid(), gid=os.getgid(), sha256=pinned,
                temporary_data_removed=True, kind="mock", target_tested=False, release_approved=False)
