"""T02.2. Replay the fixed SIM-01 messages under two isolated claim policies."""
from collections import Counter
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory

import check
import identity_mock
import orchard
from history_mock import A, B, History, ORIGINAL, OTHER, NEW
from recycle_mock import Routes, Blocked, StaleRecipient
from rehearsal_common import FIXTURE_SHA256, require_mock


POLICIES = ("explicit-history", "verified-email")
# Only the comparison run has continuous control for the three pending periods.
# No proof covers B's later use of A's original address.
PROOFS = {
    ORIGINAL: dict(subject=A, address=ORIGINAL, start=0, end=4, ref="SIM-Proof-A"),
    OTHER: dict(subject=B, address=OTHER, start=0, end=5, ref="SIM-Proof-B"),
    NEW: dict(subject=A, address=NEW, start=8, end=10, ref="SIM-Proof-A2"),
}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


@contextmanager
def _online(root, policy, create=False):
    with closing(History(root, policy, create)) as mail, closing(Routes(root, create)) as routes:
        yield mail, routes


def _contents(mail, routes):
    return dict(policy=mail.policy, messages=mail.snapshot(), received=mail.received(), unowned=mail.unowned(),
                routes=routes.snapshot(), audit=routes.audit(), subjects=sorted(mail.subjects()))


def _offline(root, policy, ref, changes):
    """The caller has closed both writers. Verify a paired copy before any route edit."""
    backup = root.parent / ref
    shutil.copytree(root, backup)
    for name in ("history.sqlite", "routes.sqlite"):
        _require((root / name).read_bytes() == (backup / name).read_bytes(), "Backup drift")
    with _online(backup, policy) as (mail, routes):
        before = _contents(mail, routes)
    digest = sha256(json.dumps(before, sort_keys=True).encode()).hexdigest()
    with closing(Routes(root, False)) as routes:
        routes.freeze(ref, set(before["subjects"]), checkpoint_sha256=digest)
        _require(routes.snapshot() == before["routes"] and routes.audit() == before["audit"],
                 "Control changed after backup")
        for action, address, target, verified in changes:
            current = routes.snapshot()
            plan = routes.plan(action, address, target=target, verified=verified)
            frozen = before["routes"][address]
            _require(routes.snapshot() == current and current[address] == frozen
                     and plan["route_id"] == frozen["id"] and plan["revision"] == frozen["revision"]
                     and plan["owner"] == frozen["owner"] and plan["target"] == (target or frozen["owner"])
                     and plan["action"] == action and plan["address"] == address, "Unexpected route plan")
            routes.apply(plan, plan["confirmation"])
    with _online(root, policy) as (mail, routes):
        after = _contents(mail, routes)
    for key in ("messages", "received", "unowned", "subjects"):
        _require(before[key] == after[key], "Route operation changed mail history")
    _require(len(after["audit"]) == len(before["audit"]) + len(changes), "Missing operator audit")
    return dict(ref=ref, state_sha256=digest, messages=len(before["messages"]),
                before=before["routes"], after=after["routes"], history_unchanged=True)


def _deny(routes, address):
    try:
        routes.accept(address)
    except Blocked:
        return
    raise ValueError("Blocked address accepted a delivery")


def _checkpoint(mail, stage):
    messages = mail.snapshot()
    owners = {name: item["owner"] for name, item in messages.items()}
    unowned = mail.unowned()
    missing = sorted(name for name, owner in owners.items() if owner is None)
    _require(sorted(unowned["pending"] + unowned["isolated"]) == missing, "Unowned count drift")
    counts = {}
    for label, subject in (("A", A), ("B", B)):
        visible = sorted(name for name, owner in owners.items() if owner == subject)
        _require(mail.visible(subject) == visible, "Mailbox list changed")
        for name, owner in owners.items():
            _require(mail.read(subject, name) == (200 if owner == subject else 404),
                     "Mailbox detail differs from ownership")
        counts[label] = len(visible)
    _require(sum(counts.values()) + len(missing) == len(messages), "Unknown owner")
    return dict(stage=stage, owners=owners, total=len(messages), retained=len(missing),
                pending=len(unowned["pending"]), isolated=len(unowned["isolated"]), **counts)


def _rotate(data):
    """Discard both old assertions. Verification at the new address is a separate event."""
    cfg = data["T02.0"]
    channels = {A: cfg["channel_a_ref"], B: cfg["channel_b_ref"]}
    directory = {NEW: A, ORIGINAL: B}
    verified = {}
    for subject, old, new in ((A, ORIGINAL, NEW), (B, OTHER, ORIGINAL)):
        login = identity_mock._Login(subject, old, identity_mock._Proof(subject, old, channels[subject]))
        # The original contact now resolves to another subject or no subject.
        previous = login.refresh(directory.get(old, ""), old)
        _require(not previous.subject and not previous.verified(channels, 0), "Old login survived rotation")
        refreshed = login.refresh(subject, new)
        _require(not refreshed.verified(channels, 0), "Old verification followed the address")
        fresh = identity_mock._Login(directory[new], new, identity_mock._Proof(subject, new, channels[subject]))
        _require(fresh.verified(channels, 0), "Missing new address verification")
        verified[new] = subject
    return verified


def _run_policy(root, data, policy, initial):
    live = root / "live"
    live.mkdir(parents=True)
    stages, claims = [], {}
    proofs = PROOFS if policy == "verified-email" else {}
    with _online(live, policy, True) as (mail, routes):
        mail.deliver("SIM-Past-A", ORIGINAL, routes.accept(ORIGINAL), 1)
        mail.deliver("SIM-Past-B", OTHER, routes.accept(OTHER), 2)
        stages.append(_checkpoint(mail, "before_login"))
        pending = routes.snapshot()
        _require(mail.login(A, ORIGINAL, False, 3) == "verification_required", "Unexpected claim")
        _require(pending == routes.snapshot() and mail.subjects() == {A}, "Expected only A's empty box")
        stages.append(_checkpoint(mail, "unverified"))
        for address, tick in ((ORIGINAL, 4), (OTHER, 5)):
            user = initial[address]
            claims[address] = mail.login(user, address, True, tick, proofs.get(address))
            _require(routes.bind(address, user) == "bound", "Initial binding failed")
        stages.append(_checkpoint(mail, "verified"))
        mail.deliver("SIM-Copy-A-01", ORIGINAL, routes.accept(ORIGINAL), 6)
        mail.deliver("SIM-Copy-B-01", OTHER, routes.accept(OTHER), 7)

    with _online(live, policy) as (mail, routes):
        stages.append(_checkpoint(mail, "new_mail_restart"))
        old_route = routes.snapshot()[ORIGINAL]
    first = _offline(live, policy, "SIM-Backup-1",
                     [("block", addr, None, False) for addr in (ORIGINAL, OTHER)])

    with _online(live, policy) as (mail, routes):
        blocked = routes.snapshot()
        old_claims = {address: routes.bind(address, subject) for address, subject in initial.items()}
        _require(set(old_claims.values()) == {"conflict"} and routes.snapshot() == blocked,
                 "Old credentials changed a blocked route")
        for address in (ORIGINAL, OTHER):
            _deny(routes, address)
        mail.deliver("SIM-Past-A2", NEW, routes.accept(NEW), 9)
        stages.append(_checkpoint(mail, "blocked"))
        fresh = _rotate(data)
        claims[NEW] = mail.login(fresh[NEW], NEW, True, 10, proofs.get(NEW))
        _require(routes.bind(NEW, fresh[NEW]) == "bound", "New address not bound")
        blocked = routes.snapshot()
        _require(routes.bind(ORIGINAL, fresh[ORIGINAL]) == "conflict" and routes.snapshot() == blocked,
                 "Verification overrode an operator block")
        stages.append(_checkpoint(mail, "rotated"))
    second = _offline(live, policy, "SIM-Backup-2",
                      [("reassign", ORIGINAL, B, fresh[ORIGINAL] == B)])

    with _online(live, policy) as (mail, routes):
        _require(routes.bind(ORIGINAL, B) == "bound", "New holder still conflicts")
        stages.append(_checkpoint(mail, "reassigned"))
        _deny(routes, OTHER)
        try:
            routes.accept(ORIGINAL, expected=old_route)
        except StaleRecipient:
            pass
        else:
            raise ValueError("Old recipient snapshot followed reassignment")
        mail.deliver("SIM-Copy-A-02", NEW, routes.accept(NEW), 12)
        mail.deliver("SIM-Copy-B-02", ORIGINAL, routes.accept(ORIGINAL), 13)

    with _online(live, policy) as (mail, routes):
        _deny(routes, OTHER)
        stages.append(_checkpoint(mail, "reassigned_restart"))
        final = _contents(mail, routes)
    return dict(stages=stages, claims=claims, continuity=list(proofs.values()), backups=[first, second],
                blocked_claims=old_claims, old_logins_invalidated=True,
                conflict_before_reassignment=True, stale_recipient_rejected=True, **final)


def _verify(report, reference, policy):
    """Check exact IDs as well as totals, independently of the mutable routing tables."""
    merged = policy == "verified-email"
    expected = {ORIGINAL: "merged", OTHER: "direct", NEW: "merged"} if merged else {
        ORIGINAL: "retained", OTHER: "retained", NEW: "retained"}
    _require(report["claims"] == expected, "Unexpected claim path")
    expected_mail = {name: item.copy() for name, item in reference["messages"].items()}
    if merged:
        for name, owner in (("SIM-Past-A", A), ("SIM-Past-B", B), ("SIM-Past-A2", A)):
            expected_mail[name]["owner"] = owner
    _require(report["messages"] == expected_mail, "Message content or ownership changed")
    # Derive every owner from the original seven IDs, independently of SQLite's counts.
    sequence = ("SIM-Past-A", "SIM-Past-B", "SIM-Copy-A-01", "SIM-Copy-B-01",
                "SIM-Past-A2", "SIM-Copy-A-02", "SIM-Copy-B-02")
    _require(report["received"] == dict(zip(sequence, (1, 2, 6, 7, 9, 12, 13))), "Receipt time drift")
    stages = (("before_login", 2, 2), ("unverified", 2, 2), ("verified", 2, 0),
              ("new_mail_restart", 4, 0), ("blocked", 5, 1), ("rotated", 5, 0),
              ("reassigned", 5, 0), ("reassigned_restart", 7, 0))
    _require(len(report["stages"]) == len(stages), "Stage count drift")
    for row, (name, size, pending) in zip(report["stages"], stages):
        owners = {key: expected_mail[key]["owner"] for key in sequence[:size]}
        for key in sequence[size - pending:size]:
            owners[key] = None
        counts = Counter(owners.values())
        _require(row["stage"] == name and row["owners"] == owners and row["pending"] == pending
                 and row["isolated"] == counts[None] - pending and row["retained"] == counts[None]
                 and row["total"] == size and row["A"] == counts[A] and row["B"] == counts[B],
                 "Ownership drift at " + name)
    routes = report["routes"]
    _require({addr: (r["state"], r["owner"], r["revision"]) for addr, r in routes.items()} ==
             {ORIGINAL: ("bound", B, 4), OTHER: ("blocked", B, 3), NEW: ("bound", A, 2)},
             "Final routes differ from SIM-01")
    _require([(r["action"], r["address"], r["revision"], r["owner"], r["target"], r["backup_ref"])
              for r in report["audit"]] == [("block", ORIGINAL, 3, A, A, "SIM-Backup-1"),
                                           ("block", OTHER, 3, B, B, "SIM-Backup-1"),
                                           ("reassign", ORIGINAL, 4, A, B, "SIM-Backup-2")],
             "Unexpected route audit")
    digests = {backup["ref"]: backup["state_sha256"] for backup in report["backups"]}
    for event in report["audit"]:
        _require(event["checkpoint_sha256"] == digests[event["backup_ref"]]
                 and event["route_id"] == routes[event["address"]]["id"], "Audit checkpoint drift")


def run():
    data = check.read(check.HERE / "mock.json")
    require_mock(data)
    initial = identity_mock.run(data)["verified_routes"]
    _require(initial == {ORIGINAL: A, OTHER: B}, "Identity fixture drift")
    reference = orchard.rehearsal_state(data)
    reports = {}
    with TemporaryDirectory(prefix="owlmail-history-") as scratch:
        for policy in POLICIES:
            result = _run_policy(Path(scratch) / policy, data, policy, initial)
            _verify(result, reference, policy)
            reports[policy] = result
    for field in ("audit_id", "confirmation"):
        _require(len({event[field] for r in reports.values() for event in r["audit"]}) == 6,
                 "Operator evidence was reused")
    return dict(task="T02.2", kind="mock", environment_ref=data["common"]["environment_ref"],
                run_ref=data["common"]["run_ref"], inventory_sha256=FIXTURE_SHA256,
                configured_policy=data["T02.0"]["claim_policy"], comparison_only="verified-email",
                public_gate="keep_closed", release_approved=False, target_tested=False, policies=reports)


def main(args):
    if args:
        print("Use the built-in SIM-01 scenario without arguments.", file=sys.stderr)
        return 2
    try:
        report = run()
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, RecursionError):
        print("T02.2 failed. Check the fixture and offline tests.", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
