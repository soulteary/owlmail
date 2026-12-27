"""Run the fixed SIM-01 history exercise on the P02 macOS arm64 pair over loopback."""
from contextlib import closing
from email import policy
from email.parser import BytesParser
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

import lab
from lab import require
from verify import control, digest, manifest


def inputs(folder):
    # The preflight scripts use sibling imports. Leave the caller's search path intact.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "preflight"))
    try:
        import batch17
        import check
        import signoff
        from rehearsal_common import require_mock
    finally:
        sys.path.pop(0)
    data = check.read(check.HERE / "mock.json")
    require_mock(data)
    return batch17.verify_pair(folder, data), signoff.run()


def snapshot(root, name):
    backup = root.parent / name
    shutil.copytree(root, backup)
    require(manifest(root) == manifest(backup), "Offline backup mismatch")


def edit(binary, root, user, action):
    """Inspect, plan and apply only while both listeners are closed."""
    require(not (root / "listeners.json").exists(), "Expected a stopped candidate")
    args = [binary, "recipient-route", "-control-database", root / "control/control.sqlite",
            "-identity-namespace", "main", "-address", user + lab.DOMAIN]

    def invoke(extra):
        result = subprocess.run(args + extra, cwd=root, env=lab.environment(root),
                                capture_output=True, check=True, timeout=8)
        return json.loads(result.stdout)

    row = invoke([])
    revision = 2 if action == "block" else 3
    require(row["subject"] == "local-" + user and row["revision"] == revision, "Route drift")
    options = ["-action", action, "-expected-route-id", row["route_id"], "-expected-revision",
               str(revision), "-reason", "SIM-01 local test"]
    if action == "reassign":
        options += ["-target-subject", "local-b"]
    plan = invoke(options)
    require(not plan["applied"] and plan["next_revision"] == revision + 1, "Offline plan mismatch")
    applied = invoke(options + ["-apply", "-offline", "-confirm-plan", plan["confirm_plan"]])
    require(applied["applied"] and applied["audit_id"] and applied["next_revision"] == revision + 1,
            "Missing route audit")
    return dict(action=action, route="SIM-Route-" + user.upper(), revision=revision + 1, audited=True)


def views(client, count, aliases=("a", "b")):
    boxes = {}
    for user, alias in zip(("a", "b"), aliases):
        labels = [f"SIM-Copy-{user.upper()}-{i:02d}" for i in range(1, count + 1)]
        boxes[user] = client.mailbox(user, labels, alias=alias)
    for user, other, alias in zip(("a", "b"), ("b", "a"), aliases):
        for item in boxes[other].values():
            client.http("GET", "/emails/{id}", user, alias=alias, id=item["id"], status=404)
    return {label: item["id"] for box in boxes.values() for label, item in box.items()}


def inspect(root, visible, expected, *, check_message=None):
    """Match all seven stopped EML files and ownership sidecars to the T02.3 replay."""
    require(not (root / "control/control.sqlite-wal").exists(), "Active WAL")
    with closing(control(root)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Control integrity")
        owners = dict(db.execute("""
            SELECT m.id, i.subject FROM identity i JOIN mailbox m
            ON m.id=i.personal_mailbox_id AND m.owner_identity_id=i.id
            WHERE i.namespace='main' AND m.state='personal'
        """))
        require(len(owners) == 2 and set(owners.values()) == {"local-a", "local-b"}, "Unexpected identity")
        states = dict(db.execute("SELECT id, state FROM mailbox"))
    mail = root / "mail"
    ids = {f.stem for f in mail.glob("*.eml")}
    require(len(ids) == 7 and ids == {f.stem for f in (mail / ".owlmail-meta").glob("*.json")},
            "Unexpected file set")
    observed, pending = {}, set()
    for key in ids:
        meta = json.loads((mail / ".owlmail-meta" / (key + ".json")).read_bytes())
        msg = BytesParser(policy=policy.default).parsebytes((mail / (key + ".eml")).read_bytes())
        label = str(msg["Subject"])
        row = expected[label]
        # SIM-Team, orchard.test and SIM-A/B map to main, example.test and local-a/b in lab.py.
        recipient = row["address"].partition("@")[0] + lab.DOMAIN
        ownership = meta["ownership"]
        require(meta["id"] == key and ownership["ingestAccountId"] == "gorge"
                and ownership["matchedRecipients"] == meta["envelope"]["to"] == [recipient], "Wrong copy")
        if check_message is None:
            require("Body " + label in msg.get_body(("plain",)).get_content(), "Wrong body")
        else:
            check_message(label, msg)
        box = ownership["mailboxId"]
        if states[box] == "pending":
            pending.add(box)
            require(label not in visible, "Pending copy visible")
            observed[label] = "isolated"
        else:
            require(visible.get(label) == key, "Personal message ID drift")
            observed[label] = "SIM-" + owners[box][-1].upper()
        require(observed[label] == row["reopened"], "Wrong owner")
    require(set(observed) == set(expected) and len(pending) == 3 and len(visible) == 4, "Incomplete history")
    return observed


def exercise(candidate, gated, root, expected):
    password = lab.prepare(root, **{"claim-policy": "explicit-history"})
    lab.reject(gated, root, "gated", "multiuser mode is not available yet")
    require(not (root / "control/control.sqlite").exists(), "Gated control created")
    stages = {}

    def stage(name, client, count, rotated=False):
        visible = views(client, count, ("a2", "a") if rotated else ("a", "b"))
        stages[name] = [count, count]
        return visible

    with lab.running(candidate, root, password) as c:
        for user in ("a", "b"):
            c.deliver([user], "SIM-Past-" + user.upper())
        require(c.get("/me/mailbox", "a", verified=False)["delivery_state"] == "verification_required",
                "Unexpected unverified state")
        stage("first_login", c, 0)
        for user in ("a", "b"):
            c.deliver([user], "SIM-Copy-" + user.upper() + "-01")
        old = stage("bound", c, 1)
    with lab.running(candidate, root, password) as c:
        require(stage("first_restart", c, 1) == old, "First restart changed history")
    snapshot(root, "before_block")
    audit = [edit(candidate, root, user, "block") for user in ("a", "b")]
    with lab.running(candidate, root, password) as c:
        for user in ("a", "b"):
            c.deliver([user], "rejected", rcpt=550)
        c.deliver(["a2"], "SIM-Past-A2")
        require(c.get("/me/mailbox", "a", alias="a2")["delivery_state"] == "bound"
                and c.get("/me/mailbox", "b", alias="a")["delivery_state"] == "conflict", "Wrong route state")
        require(stage("rotated", c, 1, True) == old, "Rotation changed history")
    snapshot(root, "before_reassign")
    audit.append(edit(candidate, root, "a", "reassign"))
    with lab.running(candidate, root, password) as c:
        require(stage("reassigned", c, 1, True) == old, "History moved")
        c.deliver(["b"], "still-rejected", rcpt=550)
        c.deliver(["a2"], "SIM-Copy-A-02")
        c.deliver(["a"], "SIM-Copy-B-02")
        current = stage("future", c, 2, True)
    with lab.running(candidate, root, password) as c:
        require(stage("final_restart", c, 2, True) == current, "Final restart changed history")
    return dict(stages=stages, offline=audit, owners=inspect(root, current, expected),
                control_integrity=True, offline_backups=2, isolated_mailboxes=3, retained=7,
                blocked_rcpt_status=550, cross_read_status=404, gated_refusal_before_control=True)


def run(folder):
    require(sys.platform == "darwin" and platform.machine() == "arm64", "Requires native macOS arm64")
    pair, reference = inputs(folder)
    hashes = {role: build["sha256"]["darwin/arm64"] for role, build in pair["builds"].items()}
    with tempfile.TemporaryDirectory(prefix="owlmail-sim01-") as directory:
        scratch = Path(directory).resolve()
        # Run private, verified copies only. Never execute a path supplied in the manifest.
        for role in ("candidate", "gated"):
            path = scratch / role
            shutil.copyfile(folder / role / "owlmail-darwin-arm64", path)
            require(digest(path) == hashes[role], "Executable drift")
            path.chmod(0o500)
        result = exercise(scratch / "candidate", scratch / "gated", scratch / "run", reference["ownership"]["copies"])
        require(all(digest(scratch / role) == sha for role, sha in hashes.items()), "Executable changed")
    return dict(kind="mock", run_ref=reference["run_ref"], environment_ref=reference["environment_ref"],
                inventory_sha256=reference["inventory_sha256"], manifest_sha256=pair["manifest_sha256"],
                claim_policy="explicit-history", platform="darwin/arm64", candidate_sha256=hashes["candidate"],
                gated_sha256=hashes["gated"], transport="loopback SMTP STARTTLS and HTTP",
                identity="synthetic local-a/local-b", passed=True, temporary_data_removed=True,
                target_tested=False, release_approved=False, public_gate="keep_closed", **result)


def main(args):
    if len(args) != 2 or args[0] != "--pair" or not args[1]:
        print("Usage: verify_history.py --pair LOCAL_BUILD_DIRECTORY", file=sys.stderr)
        return 2
    try:
        output = json.dumps(run(Path(args[1])), sort_keys=True, indent=2)
    except Exception:
        # Never echo paths, SMTP errors, headers, message content or generated credentials.
        print("Local SIM-01 history verification failed. Check the P02 pair and lab prerequisites.", file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
