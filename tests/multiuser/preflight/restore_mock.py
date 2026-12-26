"""T17.3. Disposable SIM-01 files and a scripted clock. Never open a target volume."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import stat
from tempfile import TemporaryDirectory

from delivery_mock import COPY, ICS
from history_mock import A, B, NEW, ORIGINAL, OTHER
from orchard import rehearsal_state
from recovery_mock import CALENDAR, _check, _json, _timing, _write
from rehearsal_common import FIXTURE_SHA256, require_mock


MAIL, DB = "SIM-Mail", "SIM-Control/state.sqlite"
META, STAGE = MAIL + "/.metadata", MAIL + "/.stage/SIM-Deleted.eml"
UPSTREAM, KEY = "SIM-Meta/checkpoint.json", "SIM-Config/key-source.ref"
DIRS = (MAIL, MAIL + "/.stage", "SIM-Control", "SIM-Config", "SIM-Meta")
ROUTES = {ORIGINAL: [B, 4], OTHER: ["blocked", 3], NEW: [A, 2]}
POINT, DELTA = "SIM-Point-120", "SIM-Delta-B"
STOP = ("pause_producer", "pause_claims", "inventory_attempts", "close_ingress",
        "join_maintenance", "close_writers", "check_exclusive")
ORDER = ("receipt_journal", "load_mail", "pending_cleanup", "merge_journal", "first_maintenance")
LIMITS = {A: 3, B: 4}


def _hash(content):
    return sha256(content).hexdigest()


def _eml(key):
    # Shared deliveries have identical MIME bytes. Only control records distinguish the owners.
    label = "SIM-Shared" if key.startswith("SIM-Shared-") else key
    return ("Subject: " + label + "\r\n\r\nMock content for " + label).encode("ascii")


def _samples(reference):
    rows = {}

    def add(key, address, owner, role, tick):
        rows[key] = dict(owner=owner, address=address, role=role, received_tick=tick,
                         read=key in ("SIM-Shared-A", COPY), raw_sha256=_hash(_eml(key)),
                         attachment_sha256=_hash(ICS) if key == COPY else None)

    ticks = {"SIM-Past-A": 1, "SIM-Past-B": 2, "SIM-Past-A2": 9, "SIM-Copy-A-01": 6,
             COPY: 7, "SIM-Copy-A-02": 12, "SIM-Copy-B-02": 13}
    for key, message in reference["messages"].items():
        add(key, message["address"], message["owner"], "personal" if message["owner"] else "retained", ticks[key])
    add("SIM-Shared-A", NEW, A, "shared", 20)
    add("SIM-Shared-B", ORIGINAL, B, "shared", 20)
    # Maintenance fixtures carry no additional claims or participant rights.
    add("SIM-Wait", "wait@orchard.test", None, "pending", 21)
    add("SIM-Expired", "expired@orchard.test", None, "expired", 0)
    add("SIM-Deferred", "held@orchard.test", None, "deferred", 22)
    return rows


def expected_copies(data):
    """Derive the settled inventory from the original seven messages and maintenance samples."""
    require_mock(data)
    rows = _samples(rehearsal_state(data))
    del rows["SIM-Expired"]
    return rows


def _layout(root):
    _check(not root.exists() and not root.is_symlink(), "Expected a new restore root")
    root.mkdir(mode=0o700)
    for directory in DIRS:
        (root / directory).mkdir(mode=0o700)


def _connect(root, mode):
    # Resolve all working paths against the isolated copy, never a stored absolute path.
    return closing(sqlite3.connect((root / DB).absolute().as_uri() + "?mode=" + mode, uri=True, timeout=0))


def _seed(root, data, reference, samples):
    _layout(root)
    identity, storage = data["T02.0"], data["T17.0"]
    db_state = dict(point=POINT, routes=ROUTES, limits=LIMITS, namespace=identity["namespace_ref"],
                    owners={k: m["owner"] for k, m in samples.items()}, pending_cleanup=["SIM-Expired"],
                    deferred={"SIM-Deferred": A})
    with _connect(root, "rwc") as db, db:
        db.execute("PRAGMA user_version=1")
        db.execute("CREATE TABLE control (id INTEGER PRIMARY KEY, payload BLOB NOT NULL)")
        db.execute("INSERT INTO control VALUES(1,?)", (_json(db_state),))
    (root / DB).chmod(0o600)
    settings = dict(config_ref=data["common"]["config_ref"], namespace=identity["namespace_ref"],
                    candidate_sha256=storage["candidate_sha256"], proxy_ref=identity["trusted_proxy_ref"],
                    mail=MAIL, control=DB, policy=identity["claim_policy"], ingress_open=False)
    upstream = dict(point=POINT, upstream_ref=data["T16.0"]["phorge_db_ref"],
                    ledger=reference["ledger"], projection=reference["projection"])
    files = {META: _json(dict(point=POINT, copies=samples)), CALENDAR: ICS, UPSTREAM: _json(upstream),
             MAIL + "/.mode": b"multiuser", MAIL + "/.receipt": b"SIM-Deleted", STAGE: _eml("SIM-Deleted"),
             MAIL + "/.deleted": b"SIM-Deleted", MAIL + "/.index": _json(sorted(samples)),
             MAIL + "/.log": b"SIM-01 frozen", "SIM-Config/settings.json": _json(settings),
             "SIM-Config/account.ref": b"SIM-Account", "SIM-Config/tls.ref": b"SIM-Cert", KEY: b"SIM-Escrow"}
    for name, content in files.items():
        _write(root / name, content)
    for key in samples:
        _write(root / MAIL / (key + ".eml"), _eml(key))
    return db_state, settings, upstream


def _manifest(root):
    """Host UID/GID must match the private workspace. Never publish host identifiers."""
    parent = root.parent.stat()
    files, dirs = {}, set()
    for path in [root, *root.rglob("*")]:
        info = path.lstat()
        name = path.relative_to(root).as_posix()
        mode = stat.S_IMODE(info.st_mode)
        _check((info.st_uid, info.st_gid) == (parent.st_uid, parent.st_gid), "Owner mismatch")
        if stat.S_ISDIR(info.st_mode):
            _check(mode == 0o700, "Directory permissions changed")
            dirs.add(name)
        else:
            _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and mode == 0o600, "File permissions changed")
            files[name] = dict(mode=mode, size=info.st_size, sha256=_hash(path.read_bytes()))
    _check(dirs == set(DIRS) | {"."}, "Directory set changed")
    return files


def _freeze(source, steps=STOP, writers=0):
    _check(steps == STOP and writers == 0, "Incomplete stop sequence")
    try:
        with _connect(source, "rw") as db:
            db.execute("BEGIN EXCLUSIVE")
            db.rollback()
    except sqlite3.Error as exc:
        raise ValueError("Control database not quiescent") from exc
    checkpoint = json.loads((source / UPSTREAM).read_bytes())
    states = [record["state"] for record in checkpoint["ledger"].values()]
    _check(states == ["accepted"], "Unsettled upstream work")
    return dict(order=list(steps), writers=writers, in_flight=states.count("submitting"),
                unknown=states.count("unknown"), ingress_open=False)


def _backup(source, vault, manifest):
    payload = _json({name: (source / name).read_bytes().hex() for name in manifest})
    _check(_manifest(source) == manifest, "Source changed during backup")
    _write(vault, payload, 0o400)
    return _hash(payload)


def _restore(vault, digest, manifest, target):
    info = vault.lstat()
    _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o400,
           "Backup is not a private read-only file")
    payload = vault.read_bytes()
    _check(_hash(payload) == digest and target.parent == vault.parent, "Invalid archive or destination")
    files = json.loads(payload)
    _check(files.keys() == manifest.keys(), "Backup file set mismatch")
    _layout(target)
    for name in manifest:  # Only the externally retained manifest supplies paths.
        _write(target / name, bytes.fromhex(files[name]))
    _check(_manifest(target) == manifest, "Restore manifest mismatch")


def _inspect(root, expected, samples):
    """Read-only consistency check; never reconstruct control data from messages."""
    db_state, settings, upstream = expected
    with _connect(root, "ro") as db:
        _check(db.execute("PRAGMA user_version").fetchone() == (1,)
               and db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Bad control schema")
        rows = db.execute("SELECT id, payload FROM control").fetchall()
    _check(rows == [(1, _json(db_state))], "Control, routes or ownership drift")
    control = json.loads(rows[0][1])
    copies = json.loads((root / META).read_bytes())
    ledger = json.loads((root / UPSTREAM).read_bytes())
    _check(copies == dict(point=control["point"], copies=samples) and ledger == upstream
           and ledger["point"] == control["point"], "Mixed checkpoint or metadata drift")
    _check((root / "SIM-Config/settings.json").read_bytes() == _json(settings)
           and (root / KEY).read_bytes() == b"SIM-Escrow", "Configuration or recovery reference drift")
    _check(json.loads((root / MAIL / ".index").read_bytes()) == sorted(samples)
           and (root / MAIL / ".deleted").read_bytes() == b"SIM-Deleted"
           and {p.stem for p in (root / MAIL).glob("*.eml")} == set(samples), "Mail index or deletion drift")
    return control, copies["copies"], ledger


def _load(root, copies, reference, control, upstream):
    messages = {}
    for key, row in copies.items():
        raw = (root / MAIL / (key + ".eml")).read_bytes()
        _check(_hash(raw) == row["raw_sha256"] and control["owners"][key] == row["owner"], "Mail mismatch")
        if key in reference["messages"]:
            messages[key] = dict(address=row["address"], owner=row["owner"], sha256=_hash(raw.split(b"\r\n\r\n", 1)[1]))
    state = dict(routes={k: v[0] for k, v in control["routes"].items()}, messages=messages,
                 ledger=upstream["ledger"], projection=upstream["projection"])
    ics = _hash((root / CALENDAR).read_bytes())
    _check(state == reference and ics == copies[COPY]["attachment_sha256"], "Prior rehearsal mismatch")
    return dict(state_sha256=_hash(_json(state)), ics_sha256=ics, upstream_ref=upstream["upstream_ref"],
                delivery_id=next(iter(state["ledger"])), point=control["point"])


def _recover(root, expected, samples, reference):
    """Replay the staged deletion and expired pending record once. A's deferred merge stays blocked."""
    before = _manifest(root)
    control, copies, upstream = _inspect(root, expected, samples)
    _check(before == _manifest(root), "Read-only inspection changed files")
    order = []
    receipt, stage = root / MAIL / ".receipt", root / STAGE
    if control["pending_cleanup"]:
        _check(receipt.read_bytes() == (root / MAIL / ".deleted").read_bytes()
               and stage.read_bytes() == _eml("SIM-Deleted"), "Staged copy is not fenced")
        stage.unlink()
        receipt.unlink()
    _check(not stage.exists() and not receipt.exists(), "Receipt recovery incomplete")
    order.append("receipt_journal")
    checkpoint = _load(root, copies, reference, control, upstream)
    order.append("load_mail")
    if control["pending_cleanup"]:
        for key in control["pending_cleanup"]:
            _check(copies[key]["role"] == "expired" and control["owners"][key] is None, "Invalid cleanup")
            (root / MAIL / (key + ".eml")).unlink()
            del copies[key], control["owners"][key]
        control["pending_cleanup"] = []
        (root / META).write_bytes(_json(dict(point=POINT, copies=copies)))
        (root / MAIL / ".index").write_bytes(_json(sorted(copies)))
        with _connect(root, "rw") as db, db:
            db.execute("UPDATE control SET payload=? WHERE id=1", (_json(control),))
    order.append("pending_cleanup")
    visible = {person: sorted(k for k, owner in control["owners"].items() if owner == person) for person in (A, B)}
    remaining = {person: control["limits"][person] - len(keys) for person, keys in visible.items()}
    _check(remaining == {A: 0, B: 1} and control["deferred"] == {"SIM-Deferred": A}
           and copies["SIM-Deferred"]["owner"] is None, "Unexpected capacity or deferred merge")
    order.append("merge_journal")
    settled = (control, expected[1], upstream)
    _inspect(root, settled, copies)
    order.append("first_maintenance")
    _check(tuple(order) == ORDER, "Wrong recovery sequence")
    info = dict(order=order, visible=visible, remaining=remaining, copies=copies, routes=control["routes"],
                limits=control["limits"], deleted=["SIM-Deleted", "SIM-Expired"],
                retained=sum(r["role"] == "retained" for r in copies.values()),
                pending=sum(r["role"] == "pending" for r in copies.values()), deferred=len(control["deferred"]))
    return settled, checkpoint, info


def _restart(root, expected, samples, reference):
    settled, checkpoint, info = _recover(root, expected, samples, reference)
    manifest = _manifest(root)
    again = _recover(root, settled, info["copies"], reference)
    _check((settled, checkpoint, info) == again and _manifest(root) == manifest, "Restart was not idempotent")
    return checkpoint, info


def _delta(folder):
    """Independent synthetic capture after the base point, not a write to the frozen source."""
    folder.mkdir(mode=0o700)
    raw = _eml(DELTA)
    receipt = dict(copy_id=DELTA, address=ORIGINAL, owner=B, revision=4, raw_sha256=_hash(raw),
                   delivery_id="SIM-Delta-Delivery", attempt=1, outcome="unknown", offset_seconds=180)
    _write(folder / (DELTA + ".eml"), raw, 0o400)
    _write(folder / "attempt.json", _json(receipt), 0o400)
    _write(folder / "directory.json", _json(ROUTES), 0o400)
    return _hash(_json(receipt))


def _reconcile(folder, rollback, expected_digest, info):
    """Account for new bytes separately. An unknown SMTP outcome is never rewritten or retried."""
    names = {DELTA + ".eml", "attempt.json", "directory.json"}
    _check({p.name for p in folder.iterdir()} == names, "Missing or extra delta")
    raw, record = (folder / (DELTA + ".eml")).read_bytes(), (folder / "attempt.json").read_bytes()
    receipt = json.loads(record)
    directory = json.loads((folder / "directory.json").read_bytes())
    with _connect(rollback, "ro") as db:
        control = json.loads(db.execute("SELECT payload FROM control WHERE id=1").fetchone()[0])
    _check(_hash(record) == expected_digest and _hash(raw) == receipt["raw_sha256"]
           and directory == control["routes"] == ROUTES and directory[receipt["address"]] == [B, 4]
           and receipt["owner"] == B and receipt["copy_id"] == DELTA and receipt["attempt"] == 1
           and receipt["outcome"] == "unknown" and DELTA not in control["owners"]
           and info["remaining"][B] == 1, "Unreconciled delta or stale route")
    # Preserve the supplemental record beside the isolated copy, not in the active mail set.
    for name in names:
        source = folder / name
        _check(stat.S_IMODE(source.stat().st_mode) == 0o400, "Delta capture not read-only")
        _write(rollback / "SIM-Meta" / name, source.read_bytes())
        _check((rollback / "SIM-Meta" / name).read_bytes() == source.read_bytes(), "Delta preservation failed")
    return dict(delta_copies=1, delta_attempts=1, automatic_resends=0, reconciled=True,
                disposition="copy_preserved_offline", outcome=receipt["outcome"], imported=False,
                captured_seconds=receipt["offset_seconds"], attempt_sha256=expected_digest,
                standalone_uses_multiuser=False, previous_version_accepted=False)


def _clock(row, capture, incident=180, accepted=900, end=960):
    # RPO counts recoverable bytes, including the separately verified supplemental capture.
    _check(capture["reconciled"] is True and capture["delta_copies"] == capture["delta_attempts"] == 1,
           "Cannot count an unverified delta")
    result = _timing(row, checkpoint=capture["captured_seconds"], incident=incident, accepted=accepted, resumed=end)
    return dict(result, base_seconds=120, incident_seconds=incident, accepted_seconds=accepted,
                base_only_gap_seconds=incident - 120, rpo_basis="base_plus_preserved_delta",
                freeze_start_utc=row["freeze_start_utc"], freeze_end_utc=row["freeze_end_utc"])


def _blocked(root, vault, archive, manifest, expected, samples):
    rejected = []
    for case, name, change in (
        ("missing_control", DB, Path.unlink),
        ("missing_key_source", KEY, Path.unlink),
        ("lost_permissions", META, lambda path: path.chmod(0o644)),
        ("attachment_drift", CALENDAR, lambda path: path.write_bytes(b"SIM-Changed")),
        ("mixed_checkpoint", UPSTREAM, lambda path: path.write_bytes(_json(dict(expected[2], point="SIM-Other")))),
    ):
        bad = root / case
        _restore(vault, archive, manifest, bad)
        change(bad / name)
        try:
            if case == "mixed_checkpoint":
                _inspect(bad, expected, samples)  # Detect inconsistency independently of the file hashes.
            else:
                _check(_manifest(bad) == manifest, "Changed work copy")
        except ValueError:
            rejected.append(case)
        else:
            raise ValueError("A damaged copy passed inspection")
    return rejected


def run(data):
    """Use only the bundled inventory and disposable paths. No production evidence or approvals."""
    require_mock(data)
    common, row = data["common"], data["T17.0"]
    reference = rehearsal_state(data)
    samples = _samples(reference)
    with TemporaryDirectory(prefix="orchard-restore-") as temp:
        root = Path(temp)
        source, vault = root / "source", root / row["backup_medium_ref"]
        target, rollback = root / row["restore_target_ref"], root / row["rollback_ref"]
        expected = _seed(source, data, reference, samples)
        freeze = _freeze(source)
        manifest = _manifest(source)
        archive = _backup(source, vault, manifest)
        capture = root / "SIM-Since"
        delta_hash = _delta(capture)
        _restore(vault, archive, manifest, target)
        checkpoint, recovery = _restart(target, expected, samples, reference)
        target_files = _manifest(target)
        blocked = _blocked(root, vault, archive, manifest, expected, samples)
        _restore(vault, archive, manifest, rollback)
        _check(_restart(rollback, expected, samples, reference) == (checkpoint, recovery),
               "Rollback base disagrees with restored checkpoint")
        result = _reconcile(capture, rollback, delta_hash, recovery)
        timing = _clock(row, result)
        _check(_manifest(source) == manifest and _manifest(target) == target_files
               and _hash(vault.read_bytes()) == archive and stat.S_IMODE(vault.stat().st_mode) == 0o400,
               "Frozen source, backup or first restore changed")
        return dict(
            kind="mock", task="T17.3", environment_ref=common["environment_ref"], run_ref=common["run_ref"],
            config_ref=common["config_ref"], inventory_sha256=FIXTURE_SHA256, candidate_sha256=row["candidate_sha256"],
            public_gate="keep_closed", target_tested=False, release_approved=False, ingress_open=False,
            timing_measured=False, timing=timing, checkpoint=checkpoint, freeze=freeze,
            backup=dict(files=len(manifest), bytes=sum(f["size"] for f in manifest.values()),
                        manifest_sha256=_hash(_json(manifest)), archive_sha256=archive,
                        source_unchanged=True, backup_unchanged=True, local_owner_and_modes_match=True,
                        settings_refs_only=True, initial_copies=len(samples), root_ref=row["restore_target_ref"]),
            recovery=recovery,
            restart_matches=True, rollback_matches=True, rollback=dict(result, root_ref=row["rollback_ref"]),
            blocked_controls=blocked, alerts=[dict(reason=name, owner_ref=row["stop_owner_ref"], mock=True)
                                            for name in blocked + ["post_checkpoint_unknown", "deferred_at_limit"]],
            prior_evidence=dict(source="internal/mailserver/crash_recovery_test.go", rerun=False,
                                boundaries=["after-install", "before-commit", "after-commit",
                                            "merge-sidecar-persisted", "retention-message-deleted"]),
            target_gaps=["actual_backup_tool_and_media", "target_scale_uid_gid_acl_xattr_labels",
                         "actual_system_account_tls_and_key_restore", "live_directory_queue_ledger_reconciliation",
                         "real_stop_doctor_and_candidate_restart", "process_kill_and_power_loss_not_exercised",
                         "delta_import_and_reopening", "measured_rpo_rto", "operational_alert_delivery"],
        )
