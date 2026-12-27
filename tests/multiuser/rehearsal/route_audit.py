"""T02.2. Reconcile real offline CLI plans with the two stopped SIM-01 checkpoints."""
from contextlib import closing
import json
import re
import subprocess
from typing import NamedTuple

import context19
import check
import lab
from lab import require
from verify import control, manifest
from verify_history import snapshot


def _stopped(root):
    files = ["listeners.json", "listeners.json.lock"]
    for name in ("control/control.sqlite", "upstream/metamta.sqlite"):
        files.extend(name + ext for ext in ("-wal", "-shm", "-journal"))
    require(not any((root / name).exists() for name in files), "Expected stopped SIM-01 writers")


def _name(alias):
    return "SIM-Route-" + alias.upper()


class State(NamedTuple):
    people: dict
    routes: dict
    operators: list
    conflicts: dict
    bindings: dict


def _read(root):
    """Only read a checkpointed database. Preserve real IDs in process memory."""
    _stopped(root)
    with closing(control(root)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                and not db.execute("PRAGMA foreign_key_check").fetchall()
                and not db.execute("SELECT 1 FROM merge_journal").fetchone(), "Control checkpoint changed")
        rows = db.execute("""
            SELECT i.subject, i.id, m.id FROM identity i JOIN mailbox m
            ON i.personal_mailbox_id=m.id AND m.owner_identity_id=i.id
            WHERE i.namespace='main' AND m.state='personal' AND m.retired_at IS NULL
        """).fetchall()
        people = {subject: (identity, box) for subject, identity, box in rows}
        require(set(people) == {"local-a", "local-b"} and db.execute("SELECT COUNT(*) FROM identity").fetchone()
                == (2,), "Unexpected SIM-01 subjects")
        owner = {box: subject for subject, (_, box) in people.items()}
        routes = {}
        for rid, namespace, address, box, state, revision in db.execute(
                "SELECT id, namespace, address, mailbox_id, state, revision FROM recipient_route"):
            alias = address.partition("@")[0]
            require(alias in ("a", "a2", "b") and address == alias + lab.DOMAIN and namespace == "main"
                    and box in owner, "Unexpected SIM-01 recipient")
            routes[alias] = dict(namespace=namespace, address=address, route_id=rid, revision=revision,
                                 state=state, mailbox_id=box, subject=owner[box])
        operators, conflicts, bindings = [], {}, {}
        for aid, identity, rid, src, dst, rev, raw in db.execute("""
            SELECT id, identity_id, route_id, source_id, target_id, revision, evidence
            FROM binding_audit ORDER BY rowid
        """):
            if raw == "trusted_login_conflict":
                conflicts[aid] = (identity, rid, src, dst, rev)
            elif raw == "trusted_login":
                require(rid not in bindings and rev == 2 and src not in owner, "Unexpected initial binding")
                bindings[rid] = (aid, identity, src, dst)
            else:
                evidence = json.loads(raw, object_pairs_hook=check.unique_keys)
                operators.append((aid, identity, rid, src, dst, rev, evidence))
        require(len(routes) == len(bindings), "Missing initial binding")
        for alias, route in routes.items():
            key = route["route_id"]
            user, box = people["local-" + alias[0]]
            require(key in bindings and (bindings[key][1], bindings[key][3]) == (user, box),
                    "Initial route owner changed")
    return State(people, routes, operators, conflicts, bindings)


def _public(routes):
    return {_name(alias): dict(owner="SIM-" + row["subject"][-1].upper(),
                                revision=row["revision"], state=row["state"])
            for alias, row in routes.items()}


def _conflicts(before, after, expected):
    """Use the new audit rows, without imposing a count on repeated logins."""
    require(before.conflicts.items() <= after.conflicts.items(), "Previous conflict audit disappeared")
    added = {row for key, row in after.conflicts.items() if key not in before.conflicts}
    for address, claimant in expected:
        identity, target = after.people["local-" + claimant]
        route = after.routes[address]
        require((identity, route["route_id"], route["mailbox_id"], target, route["revision"]) in added,
                "Missing SIM-01 owner conflict")


def _invoke(binary, root, alias, options=(), *, refusal=None):
    _stopped(root)
    result = subprocess.run([binary, "recipient-route", "-control-database", root / "control/control.sqlite",
                             "-identity-namespace", "main", "-address", alias + lab.DOMAIN, *options],
                            cwd=root, env=lab.environment(root), timeout=10, capture_output=True)
    if refusal:
        require(result.returncode == 1 and not result.stdout and refusal in result.stderr,
                "Expected a specific route refusal")
        return
    require(result.returncode == 0, "Offline route command failed")
    return json.loads(result.stdout, object_pairs_hook=check.unique_keys)


class RouteAudit:
    """For the disposable lab only. Never accept a route, destination or backup from the command line."""

    def __init__(self, binary, root):
        self.binary, self.root = binary, root
        self.backups = []
        self.transitions = []
        self.controls = []
        self.final = None

    def _checkpoint(self, name, count):
        before = _read(self.root)
        files = manifest(self.root)
        require(len(list((self.root / "mail").glob("*.eml"))) == count
                and (self.root / "upstream/metamta.sqlite").is_file(), "Unexpected stopped installation")
        snapshot(self.root, name)
        copy = self.root.parent / name
        require(manifest(copy) == files and _read(copy) == before, "Backup differs from stopped installation")
        self.expected_files = files
        self.backups.append((copy, files, before))
        return before

    def _change(self, before, alias, action):
        def invoke(options=(), **kwargs):
            return _invoke(self.binary, self.root, alias, options, **kwargs)

        def denied(label, options, reason):
            invoke(options, refusal=reason)
            self.controls.append(label)

        current = before.routes[alias]
        target = "local-b" if action == "reassign" else current["subject"]
        identity, box = before.people[target]
        backup = "SIM-Backup-" + str(len(self.backups))
        reason = "SIM-01 " + backup
        revision = current["revision"] + 1
        files = manifest(self.root)
        require(files == self.expected_files, "Stopped state changed after backup or last operation")
        require(invoke() == current, "Route inspection disagrees with control database")
        args = ["-action", action, "-expected-route-id", current["route_id"],
                "-expected-revision", str(current["revision"]), "-reason", reason]
        if action == "reassign":
            args.extend(["-target-subject", target])
        elif alias == "a":
            denied("direct_reassign", ["-action", "reassign", *args[2:], "-target-subject", "local-b"],
                   b"reassign requires a blocked route")

        plan = invoke(args)
        token = plan["confirm_plan"]
        require(re.fullmatch("[0-9a-f]{64}", token) and plan["applied"] is False
                and plan == dict(version=1, action=action, current=current, next_revision=revision,
                                 target_subject=target, target_mailbox_id=box, reason=reason,
                                 confirm_plan=token, applied=False), "Unexpected route plan")
        if action == "block" and alias == "a":
            denied("missing_offline", [*args, "-apply", "-confirm-plan", token],
                   b"apply requires an explicit offline declaration")
        if action == "reassign":
            previous = before.operators[0][-1]["plan_hash"]
            denied("different_plan", [*args, "-apply", "-offline", "-confirm-plan", previous],
                   b"confirmation does not match the current exact route plan")
        require(manifest(self.root) == files, "Read-only route operation changed stopped files")
        applied = invoke([*args, "-apply", "-offline", "-confirm-plan", token])
        aid = applied["audit_id"]
        require(aid and applied["applied"] is True and applied == dict(plan, applied=True, audit_id=aid),
                "Applied operation differs from confirmed plan")
        state = "blocked" if action == "block" else "bound"
        next_route = dict(current, state=state, revision=revision, mailbox_id=box, subject=target)
        evidence = dict(version=1, kind="operator_route_" + action, reason=reason, plan_hash=token)
        entry = (aid, identity, current["route_id"], current["mailbox_id"], box, revision, evidence)
        after = _read(self.root)
        require(after == before._replace(routes={**before.routes, alias: next_route},
                                         operators=before.operators + [entry])
                and invoke() == next_route, "Applied route or durable operator audit mismatch")
        if action == "reassign":
            denied("stale_revision", args, b"recipient route changed during submission")
        self.expected_files = manifest(self.root)
        changed = [path for path in files.keys() | self.expected_files.keys()
                   if files.get(path) != self.expected_files.get(path)]
        require(_read(self.root) == after and [p.as_posix() for p in changed] == ["control/control.sqlite"],
                "Expected a single control database change")
        self.transitions.append(dict(action=action, route=_name(alias), from_revision=revision - 1,
                                     revision=revision, owner="SIM-" + current["subject"][-1].upper(),
                                     target="SIM-" + target[-1].upper(), state=state, backup_ref=backup))
        return after

    def block(self):
        require(not self.backups, "Duplicate block stage")
        first = self._checkpoint("before_block", 4)
        require(not first.operators and _public(first.routes) == {
            _name(u): dict(owner="SIM-" + u.upper(), revision=2, state="bound") for u in ("a", "b")
        }, "Expected two bound original routes")
        second = self._change(first, "a", "block")
        self.blocked = self._change(second, "b", "block")

    def reassign(self):
        require(len(self.backups) == 1 and len(self.transitions) == 2, "Missing block stage")
        before = self._checkpoint("before_reassign", 5)
        require(before.people == self.blocked.people and before.operators == self.blocked.operators
                and self.blocked.bindings.items() <= before.bindings.items()
                and set(before.routes) == {"a", "b", "a2"}
                and all(before.routes[u] == self.blocked.routes[u] for u in ("a", "b"))
                and _public(before.routes)[_name("a2")] == dict(owner="SIM-A", state="bound", revision=2),
                "A login changed a blocked route or its audit")
        _conflicts(self.blocked, before, [("a", "a"), ("b", "b"), ("a", "b")])
        self.final = self._change(before, "a", "reassign")

    def verify(self, root):
        require(self.final is not None, "Incomplete route rehearsal")
        observed = _read(root)
        require(observed._replace(conflicts=self.final.conflicts) == self.final,
                "Final routes, subjects or operator audit changed")
        _conflicts(self.final, observed, [("a", "a"), ("b", "b")])
        checkpoints = {}
        for index, (copy, files, saved) in enumerate(self.backups, 1):
            require(manifest(copy) == files and _read(copy) == saved, "Route backup changed")
            checkpoints[f"SIM-Backup-{index}"] = dict(routes=_public(saved.routes), files_match=True,
                                                     operator_records=len(saved.operators))
        actions = [dict(action=r["action"], route=r["route"], revision=r["revision"], audited=True)
                   for r in self.transitions]
        return dict(actions=actions, transitions=self.transitions, checkpoints=checkpoints,
                    routes=_public(observed.routes), controls=self.controls, old_claims_conflict=True,
                    operator_records=len(observed.operators), subjects_unchanged=True, target_tested=False)
