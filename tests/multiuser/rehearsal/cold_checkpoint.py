"""T17.3. Stop the disposable SIM-01 writers and recover twice from one cold backup."""
from contextlib import closing
import sqlite3
from time import monotonic_ns

import context19
import check
import cold_delta
import cold_model
import cold_vault
import delivery
import freeze
from lab import Failure, require
import loopback
from personal_notifications import USERS
import recovery
from rehearsal_common import FIXTURE_SHA256, require_mock
import route_audit
from signoff import _digest
from verify import control


TASKS = (*freeze.TASKS, "T17.2")
OFFLINE = "e957ba063e937972e4286b87b2f744db287db9c509dedb7e1537d49fb30f4d07"
LIMITS = {"multiuser-max-messages": 3, "mail-max-messages": 8}
READ = {user: "SIM-Copy-" + user[-1] + "-01" for user in USERS}
# The mock worker has already joined. Fence new work in its SQLite fixture,
# not in an OwlMail database or a running deployment.
FENCES = {
    "producer": ("INSERT ON mail", "INSERT INTO mail(mail_id) VALUES ('SIM-Paused')"),
    "relay": ("INSERT ON outbox", "INSERT INTO outbox(outbox_id) VALUES ('SIM-Paused')"),
    "enqueue": ("INSERT ON task", "INSERT INTO task(task_id) VALUES ('SIM-Paused')"),
    "claim": ("UPDATE OF worker ON task", "UPDATE task SET worker='SIM-Paused'"),
    "submission": ("INSERT ON attempt", "INSERT INTO attempt(attempt) VALUES (2)"),
}


def _record(data, stages, *, model=None, lab=None):
    cfg = data["common"]
    record = dict(task="T17.3", kind="mock", environment_ref=cfg["environment_ref"], run_ref=cfg["run_ref"],
                  config_ref=cfg["config_ref"], inventory_sha256=FIXTURE_SHA256,
                  source="offline" if lab is None else "loopback", sources={k: _digest(stages[k]) for k in TASKS},
                  freeze_sha256=stages["T17.2"]["record_sha256"], model=model, lab=lab,
                  target_tested=False, pilot_approved=False, release_approved=False, human_signatures=[],
                  public_gate="keep_closed", service_resumed=False, published=False)
    return dict(record, record_sha256=_digest(record))


def offline(data, stages):
    require_mock(data)
    require(_digest({k: stages[k] for k in TASKS}) == OFFLINE
            and _digest(stages["T17.2"]) == _digest(freeze.offline(data, stages)), "Different offline checkpoint")
    return _record(data, stages, model=cold_model.rehearse(data))


def _inventory(db):
    def count(query):
        return db.execute("SELECT count(*) FROM " + query).fetchone()[0]

    counts = dict(unrelayed=count("outbox WHERE relayed IS NOT 1"), unfinished=count("task WHERE finished IS NOT 1"),
                  in_flight=count("ledger WHERE state IN ('prepared','submitting')"),
                  accepted_pending=count("ledger WHERE state='accepted' AND pending IS NOT 0"),
                  unknown=count("ledger WHERE state='unknown'"))
    require(not any(counts.values()) and count("attempt") == count("ledger") == 1
            and count("ledger WHERE state='accepted' AND pending=0") == 1
            and count("attempt WHERE outcome='accepted'") == 1, "Unsettled SIM-01 queue")
    return dict(counts, accepted=1, attempts=1)


def _pause(root, before):
    with closing(sqlite3.connect((root / delivery.DB).as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        for name, (event, probe) in FENCES.items():
            db.execute(f"CREATE TRIGGER pause_{name} BEFORE {event} BEGIN SELECT RAISE(ABORT,'paused'); END")
            try:
                db.execute(probe)
            except sqlite3.IntegrityError as exc:
                require(str(exc) == "paused", "Unexpected write refusal")
            else:
                raise Failure("Mock writer still active")
        counts = _inventory(db)
    require(delivery.inspect(root) == before, "Queue changed during pause")
    return dict(counts, blocked_writes=list(FENCES), queue_ref=before["queue_ref"],
                delivery_ref=before["record"]["delivery_id"], projection_revision=before["projection_revision"])


def _quota(settings, owners):
    limits = {k: settings.get(k) for k in LIMITS}
    require(_digest(limits) == _digest(LIMITS), "Different checkpoint limits")
    counts = list(owners.values())
    free = {user: limits["multiuser-max-messages"] - counts.count(user) for user in USERS}
    remaining = limits["mail-max-messages"] - len(counts)
    require(remaining == 1 and all(v == 1 for v in free.values()), "Unexpected available space")
    return dict(limits=limits, available_global=remaining, available_personal=free)


def _checkpoint(root, install, inventory):
    route_audit._stopped(root)
    install.verify_stopped(root)
    routes = route_audit._public(route_audit._read(root).routes)
    require(routes == install.observations["T02.2"]["audit"]["routes"], "Checkpoint routes changed")
    with closing(control(root)) as db:
        require(db.execute("SELECT 1 FROM retention_journal WHERE state='pending'").fetchone() is None
                and db.execute("SELECT 1 FROM merge_journal").fetchone() is None, "Pending maintenance")
    with closing(sqlite3.connect((root / delivery.DB).as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        triggers = db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall()
        expected = {"capture_projection"} | {"pause_" + name for name in FENCES}
        require({row[0] for row in triggers} == expected
                and _inventory(db).items() <= inventory.items(), "Upstream checkpoint changed")
    for label, key in install.ids.items():
        meta = check.read(root / "mail/.owlmail-meta" / (key + ".json"))
        require(meta["read"] is (label in READ.values()), "Checkpoint read flags changed")
    entries = recovery._manifest(root)
    recovery._checkpoint(root, entries)
    quota = _quota(check.read(root / "config/settings.json"), install.observations["owners"])
    return entries, dict(routes=routes, identities=2, mail=len(install.ids), isolated=install.observations["isolated"],
                         read=len(READ), cleanup_pending=0, merge_pending=0, stopped=True, **quota)


def _personal(client, install):
    summary = {}
    for user, opts in USERS.items():
        first, other = READ[user], "SIM-Copy-" + user[-1] + "-02"
        rows = client.mailbox(expected=[first, other], **opts)
        stats = client.get("/emails/stats", **opts)
        require(all(rows[k]["id"] == install.ids[k] and rows[k]["read"] is (k == first) for k in (first, other))
                and (stats["total"], stats["read"], stats["unread"]) == (2, 1, 1), "Personal read state changed")
        summary[user] = dict(total=2, read=1, unread=1)
    return summary


def _recover(vault, folder, install, inventory, entries, checkpoint, marks=None):
    vault.restore(folder)
    recovery._verify(folder, entries)
    if marks is not None:
        marks["restore"] = monotonic_ns()
    install.diagnose(folder)
    recovery._verify(folder, entries)
    if marks is not None:
        marks["doctor"] = monotonic_ns()
    starts = ("first_start", "restart") if marks is not None else ("rollback",)
    for stage in starts:
        with install.restored(folder) as client:
            require(install.reread(client, folder) == install.expected, "Changed restored mailbox")
            # Both personal deliveries fit separately. The pair would make nine copies.
            client.deliver(["a2", "a"], "SIM-Over-Cap", data=451)
            personal = _personal(client, install)
        current, state = _checkpoint(folder, install, inventory)
        require(state == checkpoint and recovery._stable(current) == recovery._stable(entries),
                "Startup changed the checkpoint")
        if marks is not None:
            marks[stage] = monotonic_ns()
    return current, dict(doctor_read_only=True, starts=len(starts), personal=personal, snapshot=install.expected,
                         over_capacity_probe_status=451, checkpoint_matches=True, from_original_backup=True)


def _drill(data, scratch, install, joint):
    folders = ("original", "branch", "recovered", "rollback", "vault", "extra")
    root, branch, recovered, rollback, store, extra = (scratch / name for name in folders)
    store.mkdir(mode=0o700)
    extra.mkdir(mode=0o700)
    with install.start(root) as client:
        require(install.reread(client, root) == install.expected, "Changed original mailbox")
        for user, label in READ.items():
            client.http("PATCH", "/emails/{id}/read", id=install.ids[label], **USERS[user])
        _personal(client, install)
        marks = {"pause": monotonic_ns()}
        inventory = _pause(root, install.observations["T16.1"])
        marks["inventory"] = monotonic_ns()
    route_audit._stopped(root)
    marks["stopped"] = monotonic_ns()
    original, checkpoint = _checkpoint(root, install, inventory)
    marks["checkpoint"] = monotonic_ns()
    vault = cold_vault.capture(root, store)
    marks["backup"] = monotonic_ns()
    vault.restore(branch)
    delta = cold_delta.capture(data, branch, install.start, extra)
    marks["captured"] = delta.captured_ns
    vault.verify()
    marks["incident"] = monotonic_ns()
    current, restored = _recover(vault, recovered, install, inventory, original, checkpoint, marks)
    vault.verify()
    marks["accepted"] = monotonic_ns()
    fallback, rolled = _recover(vault, rollback, install, inventory, original, checkpoint)
    require(rolled == dict(restored, starts=1), "Inconsistent rollback")
    marks["rollback"] = monotonic_ns()
    disposition = delta.reconcile(recovered, rollback)
    _check_delta(disposition)
    recovery._verify(recovered, current)
    recovery._verify(rollback, fallback)
    vault.verify()
    marks["end"] = monotonic_ns()
    controls = vault.controls()
    require(controls == joint["T17.1"]["blocked_controls"], "Different damaged-copy controls")
    return dict(inventory=inventory, checkpoint=checkpoint, backup=vault.summary(), recovery=restored,
                rollback=rolled, controls=controls, delta=disposition, measurement=cold_model.measure(marks))


def _check_delta(row):
    counts = ("delta_copies", "delta_attempts", "missing_copies", "missing_attempts",
              "missing_base_copies", "unrecoverable_copies", "automatic_resends", "user_available_delta_copies")
    require(all(type(row[k]) is int for k in counts)
            and row["outcome"] == "unknown" and row["captured_offline"] is row["reconciled"] is True
            and row["user_available"] is row["imported"] is row["resend_approved"] is False
            and row["delta_copies"] == row["delta_attempts"] == row["missing_copies"] == row["missing_attempts"] == 1
            and row["missing_base_copies"] == row["unrecoverable_copies"] == row["automatic_resends"]
            == row["user_available_delta_copies"] == 0, "Unresolved SIM-01 delta accounting")


def live(candidate, gated, data, reference, stages, joint, ownership, selected):
    require(_digest(offline(data, stages)) == _digest(stages["T17.3"]), "Different offline recovery model")
    program = freeze._program(data, reference, stages, joint)
    prior = freeze.checked_record(data, stages, joint, program, joint["T17.2"]["load_result"])
    require(_digest(prior) == _digest(joint["T17.2"]), "Different local freeze")
    with loopback.programs(candidate, gated) as (scratch, platform, pins):
        require(platform == program["platform"] and pins == program["sha256"], "Wrong recovery program")
        install = loopback.prepare_history(scratch / "candidate", scratch / "gated", scratch / "original",
                                           ownership, stages["T16.1"], selected, limits=LIMITS)
        observed = install.observations
        require(all(_digest(observed[k]) == _digest(joint[k]) for k in ("T02.1", "settings_check", "T16.1"))
                and _digest(dict(observed["T02.2"], recovery_matches=True)) == _digest(joint["T02.2"])
                and install.expected == joint["T17.1"]["snapshot"], "Changed recovery inputs")
        result = _drill(data, scratch, install, joint)
    return _record(data, joint, lab=dict(result, program=program, temporary_data_removed=True))
