#!/usr/bin/env python3
"""Verify a review-only candidate and a separate gated executable on loopback."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from urllib.parse import quote

from lab import ATTACHMENT, REPO, Failure, prepare, reject, require, running, wait_until


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def policy(explicit):
    return {"claim-policy": "explicit-history" if explicit else "verified-email"}


def refusals(binary, gated, root, explicit=False):
    template = root / "template"
    prepare(template, **policy(explicit))
    reject(gated, template, "normal gate", "multiuser mode is not available yet")
    require(not (template / "control/control.sqlite").exists(), "gated binary initialized an authority")
    if explicit:
        reject(binary, template, "unapproved policy", "multiuser review requires claim-policy explicit-history",
               **policy(False))
        require(not (template / "control/control.sqlite").exists(), "unapproved policy initialized an authority")
        print("PASS verified-email refused before control initialization", flush=True)
    no_compat = "cannot enable MCP, REST compatibility or disable-web"
    no_external = "external attachment storage, relay and webhooks are not supported"
    cases = [
        ("identity-trusted-proxies", "0.0.0.0/0", "unrestricted proxy trust"),
        ("identity-subject-header", "X-Auth-Email", "distinct identity headers"),
        ("claim-policy", "implicit", "explicit claim-policy"),
        ("tls", "false", "requires TLS"),
        ("smtp-auth-require-tls", "false", "requires TLS"),
        ("tls-key", template / "config/cert.pem", "load TLS certificate"),
        ("system-smtp-accounts-file", template / "absent", "open system SMTP accounts"),
        ("system-smtp-accounts-file", template / "config/settings.json", "invalid system SMTP accounts"),
        ("recipient-allowed-domains", "other.test", "account domain must be allowed"),
        ("recipient-allowed-domains", "*.example.test", "invalid allowed recipient domain"),
        ("control-database", "relative.db", "absolute control-database"),
        ("control-database", template / "control", "control database must be regular"),
        ("mail-directory", template / "config/settings.json", "not a directory"),
        ("multiuser-max-messages", 0, "quotas and retention limits must be positive"),
        ("pending-cleanup-interval", "0s", "positive duration"),
        ("mcp-enabled", "true", no_compat),
        ("mcp-extra-tools", "delete_email", no_compat),
        ("maildev-rest-compat", "true", no_compat),
        ("mailcatcher-rest-compat", "true", no_compat),
        ("s3-enabled", "true", no_external),
        ("outgoing-host", "127.0.0.1", no_external),
        ("auto-relay", "true", no_external),
        ("webhook-config", template / "absent.json", no_external),
    ]
    for index, (flag, value, reason) in enumerate(cases):
        directory = root / f"rejected-{index}"
        shutil.copytree(template, directory)
        reject(binary, directory, flag, reason, **{flag: value})
    reject(binary, template, "nested control", "control-database must be outside",
           **{"control-database": template / "mail/control.sqlite"})
    print(f"PASS gated refusal and {len(cases) + 1} candidate configuration refusals", flush=True)


def verify_attachment(client, item, user="a"):
    files = item["attachments"]
    require(len(files) == 1 and files[0]["fileName"] == "proof.bin", "missing restored attachment")
    content = client.http("GET", "/emails/{id}/attachments/{filename}", user, id=item["id"],
                          filename=quote(files[0]["generatedFileName"], safe=""))
    require(content == ATTACHMENT, "attachment bytes changed")


def routes(binary, root, explicit=False):
    password = prepare(root, **policy(explicit))
    with running(binary, root, password) as c:
        c.http("GET", "/openapi.json", None, status=401)
        c.http("GET", "/emails", None, status=401)
        for path in ("/health", "/ready"):
            c.http("GET", path, None)
        contract = c.get("/openapi.json")
        reference = json.loads((REPO / "openapi/multiuser.json").read_text())
        require(contract == reference and contract["info"]["title"] == "OwlMail multiuser HTTP API",
                "unexpected OpenAPI JSON")
        if explicit:
            require(contract.get("x-owlmail-review-claim-policy") == "explicit-history"
                    and contract.get("x-owlmail-review-only") is True
                    and contract.get("x-owlmail-public-startup-gated") is True,
                    "missing restricted review scope")
        require(c.http("GET", "/openapi.yaml").strip() == (REPO / "openapi/multiuser.yaml").read_bytes().strip(),
                "unexpected OpenAPI YAML")
        documented = {(method.upper(), path) for path, item in contract["paths"].items()
                      for method in item if method in ("get", "put", "post", "patch", "delete", "head", "options", "trace")}
        settings = c.get("/settings")
        require(settings["mode"] == "multiuser" and settings["refreshIntervalSeconds"] == 15 and
                settings["capabilities"] == dict(mcp=False, websocket=False, relay=False, webhooks=False),
                "capabilities mismatch")
        require(c.get("/settings/outgoing")["enabled"] is False, "outgoing active")
        require(c.get("/relay-jobs")["jobs"] == [] and c.get("/webhook-deliveries")["enabled"] is False,
                "unexpected deliveries")
        require(c.get("/me/mailbox")["delivery_state"] == "bound", "identity did not bind")
        blocked = [
            ("POST", "/mcp"), ("GET", "/api/email"), ("GET", "/messages"),
            ("GET", "/api/v1/ws"), ("POST", "/api/v1/emails/reload"),
            ("GET", "/api/v1/emails/probe/actions/relay/preflight"),
            ("POST", "/api/v1/emails/probe/actions/relay"),
            ("POST", "/api/v1/relay-jobs/probe/retry"),
            ("POST", "/api/v1/webhook-deliveries/probe/retry"),
            ("PUT", "/api/v1/settings/outgoing"), ("PATCH", "/api/v1/settings/outgoing"),
        ]
        for method, path in blocked:
            c.http(method, path, absolute=True, status=404)

        if explicit:
            c.mailbox("b", [])  # Bind before delivery. Pending history stays isolated.
        cursor = c.get("/emails/cursor")["cursor"]
        c.deliver(["a"], "proof", attachment=ATTACHMENT)
        c.deliver(["a", "b"], "shared", run="u3-shared")
        messages = c.mailbox("a", ["proof", "shared"])
        item = messages["proof"]
        message_id, run_id = item["id"], messages["shared"]["id"]
        require(c.get("/emails/stats")["unread"] == 2 and c.get("/emails/preview")["total"] == 2,
                "incorrect statistics")
        require(c.get("/emails/{id}", id=message_id)["subject"] == "proof", "wrong message")
        require(b"Body proof" in c.http("GET", "/emails/{id}/html", id=message_id), "HTML mismatch")
        raw = c.http("GET", "/emails/{id}/raw", id=message_id)
        require(b"Subject: proof" in raw and raw == c.http("GET", "/emails/{id}/source", id=message_id),
                "raw and source mismatch")
        verify_attachment(c, item)
        with zipfile.ZipFile(io.BytesIO(c.http("GET", "/emails/export"))) as archive:
            require(sorted(archive.namelist()) == sorted([message_id + ".eml", run_id + ".eml"])
                    and archive.read(message_id + ".eml") == raw, "ZIP mismatch")
        report = json.loads(c.http("POST", "/emails/{id}/check", id=message_id, body={"attachment_count": 1}))
        require(report["passed"] is True, "assertion mismatch")
        result = json.loads(c.http("POST", "/emails/wait", body={"after": cursor, "run_id": "u3-shared",
                                                                  "timeout_seconds": 1}))
        require(result["timed_out"] is False and [m["id"] for m in result["emails"]] == [run_id], "wait mismatch")
        c.http("PATCH", "/emails/{id}/read", id=message_id)
        require(c.get("/emails/stats")["read"] == 1, "read did not persist")
        c.http("PATCH", "/emails/batch/read", body={"ids": [run_id]})
        require(c.get("/emails/stats")["read"] == 2, "batch read failed")
        c.http("DELETE", "/emails/{id}", id=message_id)
        result = json.loads(c.http("DELETE", "/test-runs/{runID}/emails", runID="u3-shared"))
        require(result["deleted"] == [run_id] and result["failed"] == [] and not result["more_possible"],
                "incorrect run cleanup")
        c.mailbox("a", [])
        c.deliver(["a"], "batch")
        c.deliver(["a"], "all")
        batch = c.mailbox("a", ["batch", "all"])
        c.http("PATCH", "/emails/read")
        require(c.get("/emails/stats")["read"] == 2, "read all failed")
        c.http("DELETE", "/emails/batch", body={"ids": [batch["batch"]["id"]]})
        c.mailbox("a", ["all"])
        c.http("DELETE", "/emails")
        c.mailbox("a", [])
        other = c.mailbox("b", ["shared"])["shared"]
        require(not other["read"] and other["id"] != run_id, "cross-mailbox mutation")
        require(c.seen == documented, "runtime route coverage differs from OpenAPI")
    print(f"PASS OpenAPI JSON/YAML, all {len(documented)} operations, {len(blocked)} disabled routes and personal scope", flush=True)


def control(root, readonly=True):
    uri = (root / "control/control.sqlite").as_uri()
    return sqlite3.connect(uri + ("?mode=ro&immutable=1" if readonly else "?mode=rw"), uri=True)


def manifest(directory):
    result = {}
    for path in directory.rglob("*"):
        require(not path.is_symlink() and (path.is_dir() or path.is_file()), "unsupported backup entry")
        result[path.relative_to(directory)] = (path.stat().st_mode, digest(path) if path.is_file() else None)
    return result


def journal(root, expected):
    # Only after a clean process exit, with SQLite sidecars fully checkpointed.
    db_dir = root / "control"
    require(not any((db_dir / ("control.sqlite" + ext)).exists() for ext in ("-wal", "-shm", "-journal")),
            "SQLite sidecars still active")
    with closing(control(root)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "control integrity failed")
        rows = db.execute("SELECT state FROM merge_journal").fetchall()
        require(rows == ([] if expected is None else [(expected,)]), "merge journal mismatch")


def quota_and_recovery(binary, parent, explicit=False):
    root, backup, restored = (parent / name for name in ("live", "snapshot", "restored"))
    password = prepare(root, **policy(explicit), **{"multiuser-max-messages": 2, "mail-max-messages": 4})
    with running(binary, root, password) as c:
        for user in ("a", "b"):
            c.mailbox(user, [])
        c.deliver(["a"], "keep", attachment=ATTACHMENT)
        c.deliver(["a"], "release")
        c.deliver(["b"], "unrelated")
        c.deliver(["b", "a"], "over-personal", data=451)
        a = c.mailbox("a", ["keep", "release"])
        b = c.mailbox("b", ["unrelated"])
        c.http("PATCH", "/emails/{id}/read", id=a["keep"]["id"])
        original = c.http("GET", "/emails/{id}/raw", id=a["keep"]["id"])
        c.deliver(["new"], "history")
        c.deliver(["b"], "over-global", data=451)
        state = c.get("/me/mailbox", alias="new")
        expected = "retained" if explicit else "merging"
        require(state["delivery_state"] == "bound" and state["history_state"] == expected,
                "full mailbox did not respect the claim policy")
        if not explicit:
            require(state["action"] == "retry", "missing deferred merge retry")
        c.mailbox("a", ["keep", "release"], alias="new")
        c.mailbox("b", ["unrelated"])
    journal(root, None if explicit else "pending")
    before = manifest(root)
    require(Path("mail/.owlmail-multiuser") in before and Path("mail/.owlmail-meta") in before
            and Path("control/control.sqlite") in before, "incomplete installation")
    shutil.copytree(root, backup)
    require(before == manifest(backup), "snapshot manifest mismatch")
    shutil.copytree(backup, restored)
    require(before == manifest(restored), "restore manifest mismatch")
    journal(restored, None if explicit else "pending")
    with running(binary, restored, password) as c:
        require(c.get("/me/mailbox", alias="new")["history_state"] == expected,
                "restart changed the history policy")
        current = c.mailbox("a", ["keep", "release"], alias="new")
        require(all(current[k]["id"] == a[k]["id"] for k in a) and current["keep"]["read"]
                and not current["release"]["read"], "ownership, IDs or read state lost")
        require(c.http("GET", "/emails/{id}/raw", id=current["keep"]["id"], alias="new") == original,
                "restored raw message mismatch")
        verify_attachment(c, current["keep"])
        require(c.mailbox("b", ["unrelated"])["unrelated"]["id"] == b["unrelated"]["id"],
                "unrelated mailbox changed")
        c.http("GET", "/emails/{id}", "b", id=a["keep"]["id"], status=404)
        c.deliver(["b"], "still-full", data=451)
        c.http("DELETE", "/emails/{id}", id=current["release"]["id"], alias="new")
        if explicit:
            c.deliver(["new"], "future")
            current = c.mailbox("a", ["keep", "future"], alias="new")
            c.deliver(["new"], "over-personal-again", data=451)
            c.http("DELETE", "/emails/{id}", id=current["future"]["id"], alias="new")
        else:
            wait_until(lambda: c.get("/me/mailbox", alias="new")["history_state"] == "complete", "merge completion")
            merged = c.mailbox("a", ["keep", "history"], alias="new")
            require(merged["keep"]["read"] and not merged["history"]["read"], "merged status mismatch")
            c.deliver(["new"], "over-personal-again", data=451)
        c.deliver(["b"], "space-released")
        c.mailbox("b", ["unrelated", "space-released"])
    journal(restored, None if explicit else "complete")
    with running(binary, restored, password) as c:
        if explicit:
            final = c.mailbox("a", ["keep"], alias="new")
            require(c.get("/me/mailbox", alias="new")["history_state"] == "retained"
                    and final["keep"]["id"] == a["keep"]["id"] and final["keep"]["read"],
                    "isolated history or committed mail changed")
        else:
            final = c.mailbox("a", ["keep", "history"], alias="new")
            require(final["history"]["id"] == merged["history"]["id"] and final["keep"]["read"],
                    "merge replay changed committed mail")
        c.mailbox("b", ["unrelated", "space-released"])
    # Exercise loss only on a third copy, preserving the backup and original.
    lost = parent / "missing-authority"
    shutil.copytree(backup, lost, ignore=shutil.ignore_patterns("control.sqlite", "control.sqlite.*"))
    reject(binary, lost, "missing authority", "open control database")
    require(not (lost / "control/control.sqlite").exists() and manifest(lost / "mail") == manifest(root / "mail"),
            "lost control database was recreated or mail changed")
    require(before == manifest(backup) == manifest(root), "original or backup changed after restore")
    history = "isolated history" if explicit else "deferred merge"
    print(f"PASS personal/global quotas, atomic RCPT group, {history}, cold restore, capacity release,"
          " completed restart and missing authority refusal", flush=True)


def disk_quota(binary, root, explicit=False):
    password = prepare(root, **policy(explicit), **{"multiuser-max-disk-mb": 1, "mail-max-disk-mb": 2})
    with running(binary, root, password) as c:
        c.mailbox("a", [])
        c.mailbox("b", [])
        # The raw MIME alone fits in 1 MiB. Its decoded attachment must count too.
        c.deliver(["a"], "too-large", attachment=b"x" * (480 << 10), data=451)
        c.mailbox("a", [])
        content = b"x" * (300 << 10)
        c.deliver(["a"], "first", attachment=content)
        c.deliver(["a"], "second", attachment=content, data=451)
        c.deliver(["b"], "other", attachment=content)
        c.mailbox("c", [])
        c.deliver(["c"], "over-global-disk", attachment=content, data=451)
        c.mailbox("c", [])
        first = c.mailbox("a", ["first"])["first"]
        c.http("DELETE", "/emails/{id}", id=first["id"])
        c.deliver(["a"], "second", attachment=content)
        c.mailbox("a", ["second"])
        c.mailbox("b", ["other"])
    print("PASS personal/global disk admission, isolation and capacity release", flush=True)


def age(root, subjects):
    # Only the stopped, temporary installation is changed. Its sidecar sequence
    # is the authoritative receipt clock, unlike the old Date in every message.
    old = int(time.time()) - 3 * 86400
    found = {}
    for path in (root / "mail/.owlmail-meta").glob("*.json"):
        metadata = json.loads(path.read_text())
        raw = (root / "mail" / (metadata["id"] + ".eml")).read_bytes()
        for subject in subjects:
            if ("Subject: " + subject + "\r\n").encode() in raw:
                require(subject not in found, "duplicate clock fixture")
                metadata["sequence"] = datetime.fromtimestamp(old, timezone.utc).isoformat()
                path.write_text(json.dumps(metadata))
                found[subject] = metadata["id"]
    require(set(found) == set(subjects), "missing clock fixture")
    with closing(control(root, readonly=False)) as db, db:
        db.execute("UPDATE mailbox SET created_at=? WHERE state='pending' AND retired_at IS NULL", (old,))
    return found


def retention(binary, root, explicit=False):
    password = prepare(root, **policy(explicit), **{"multiuser-max-pending": 1})
    with running(binary, root, password) as c:
        c.mailbox("a", [])
        c.deliver(["a"], "personal")
        c.deliver(["pending"], "expired", attachment=ATTACHMENT)
        c.deliver(["pending"], "fresh")
        c.deliver(["next"], "blocked", rcpt=451)
    expired = age(root, ["personal", "expired"])["expired"]
    with running(binary, root, password) as c:
        require(all(not (root / "mail" / path).exists() for path in
                    (expired, expired + ".eml", ".owlmail-meta/" + expired + ".json")), "expired artifacts retained")
        c.mailbox("a", ["personal"])
        c.deliver(["next"], "still-blocked", rcpt=451)
    fresh = age(root, ["fresh"])["fresh"]
    with running(binary, root, password) as c:
        require(not (root / "mail" / (fresh + ".eml")).exists(), "empty mailbox cleanup failed")
        c.deliver(["next"], "replacement")
        if explicit:
            c.mailbox("next", [])
            c.deliver(["next"], "after-binding")
            c.mailbox("next", ["after-binding"])
        else:
            c.mailbox("next", ["replacement"])
        c.mailbox("a", ["personal"])
    with closing(control(root)) as db:
        rows = db.execute("SELECT retired FROM retention_audit").fetchall()
        require((0,) in rows and rows.count((1,)) == 1, "incomplete retention audit")
        require(db.execute("SELECT count(*) FROM retention_journal WHERE state='pending'").fetchone()[0] == 0,
                "unfinished retention journal")
    print("PASS pending quota, selective expiry, tombstone audit and slot reuse", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--gated", type=Path, required=True)
    parser.add_argument("--explicit-only", action="store_true",
                        help="require explicit-history and reject verified-email in the review candidate")
    parser.add_argument("--scratch", type=Path, help="existing directory for a private temporary child")
    args = parser.parse_args()
    os.umask(0o077)
    binary, gated = args.candidate.resolve(strict=True), args.gated.resolve(strict=True)
    hashes = digest(binary), digest(gated)
    require(hashes[0] != hashes[1], "candidate and gated builds must differ")
    print("candidate sha256", hashes[0], flush=True)
    print("gated sha256", hashes[1], flush=True)
    with tempfile.TemporaryDirectory(prefix="owlmail-local-", dir=args.scratch) as tmp:
        root = Path(tmp).resolve()
        refusals(binary, gated, root, args.explicit_only)
        routes(binary, root / "contract", args.explicit_only)
        quota_and_recovery(binary, root, args.explicit_only)
        disk_quota(binary, root / "disk", args.explicit_only)
        retention(binary, root / "retention", args.explicit_only)
    require(hashes == (digest(binary), digest(gated)), "build changed during verification")
    print("PASS local candidate checks with synthetic identity. Release approval is separate.")


if __name__ == "__main__":
    try:
        main()
    except Failure as error:
        sys.exit("FAIL " + str(error))
    except Exception as error:
        # Keep paths, credentials, SMTP results, proxy assertions and mail private.
        sys.exit(f"FAIL {type(error).__name__} during local verification")
