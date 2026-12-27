"""T17.1. Cold restore of the disposable SIM-01 installation and its upstream ledger."""
import base64
from contextlib import closing
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from pathlib import Path
import sqlite3
import stat
from tempfile import TemporaryDirectory
from time import monotonic_ns
from typing import NamedTuple, Optional
from zipfile import ZipFile

import context19  # shared sibling imports
import delivery
from lab import Failure, require
import rehearse
from delivery_mock import COPY, ICS
from rehearsal_common import require_mock


CONTROL = "control/control.sqlite"
UPSTREAM = delivery.DB.as_posix()
KEY = "config/key.pem"


def offline(data):
    require_mock(data)
    return rehearse.run()["tasks"]["T17.1"]


class Entry(NamedTuple):
    mode: int
    uid: int
    gid: int
    size: Optional[int]
    digest: Optional[bytes]


def _manifest(root):
    """Keep the full manifest private, outside the archive. Include empty directories."""
    entries = {}

    def visit(path):
        info = path.lstat()
        name = path.relative_to(root).as_posix()
        mode = stat.S_IMODE(info.st_mode)
        directory = stat.S_ISDIR(info.st_mode)
        require(directory or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
                "Unexpected link or special file in SIM-01")
        digest = None if directory else sha256(path.read_bytes()).digest()
        entries[name] = Entry(mode, info.st_uid, info.st_gid, None if directory else info.st_size, digest)
        if directory:
            for child in path.iterdir():
                visit(child)

    visit(root)
    return entries


def _checkpoint(root, entries):
    require(entries["."].mode == 0o700 and "listeners.json" not in entries,
            "Expected a private stopped installation")
    required = (CONTROL, UPSTREAM, KEY, "config/settings.json", "config/accounts.yaml",
                "config/cert.pem", "mail/.owlmail-multiuser")
    require(all(name in entries and entries[name].digest for name in required), "Incomplete SIM-01 checkpoint")
    for name in (CONTROL, UPSTREAM):
        require(not any(name + ext in entries for ext in ("-wal", "-shm", "-journal")),
                "Expected clean SQLite shutdown")
        with closing(sqlite3.connect((root / name).as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Damaged SQLite database")
    delivery.inspect(root)

    messages = list((root / "mail").glob("*.eml"))
    require(len(messages) == 7 and {p.stem for p in messages} ==
            {p.stem for p in (root / "mail/.owlmail-meta").glob("*.json")}, "Incomplete SIM-01 mail set")
    calendars = []
    for path in messages:
        msg = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        for part in msg.walk():
            if part.get_filename() == COPY + ".ics":
                require(part.get_payload(decode=True) == ICS, "Calendar bytes changed")
                calendars.append(path.relative_to(root).as_posix())
    require(len(calendars) == 1, "Expected one SIM-01 calendar")
    return calendars[0]


def _stable(entries):
    # Live requests can update control records and read flags. EML bytes and the
    # settled upstream fixture must never change, even for the three hidden copies.
    return {name: entry for name, entry in entries.items()
            if name.startswith(("upstream/", "config/")) or name.endswith(".eml")}


def _archive_digest(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o400,
            "Expected a private read-only archive")
    return sha256(path.read_bytes()).digest()


def _backup(root, entries, vault):
    with ZipFile(vault, "x") as archive:
        for name, entry in entries.items():
            if entry.digest is not None:
                archive.writestr(name, (root / name).read_bytes())
    vault.chmod(0o400)
    require(_manifest(root) == entries, "Source changed during backup")
    return _archive_digest(vault)


def _verify(root, entries):
    require(_manifest(root) == entries, "Restored manifest mismatch")


def _restore(vault, checksum, entries, target):
    require(target.parent == vault.parent and not target.exists() and not target.is_symlink(),
            "Restore requires a new location")
    require(_archive_digest(vault) == checksum, "Backup changed")
    with ZipFile(vault) as archive:
        require(sorted(archive.namelist()) == sorted(k for k, v in entries.items() if v.digest is not None),
                "Unexpected archive file set")
        # Only the original in-memory inventory supplies names and modes, never ZIP metadata.
        for name, entry in entries.items():
            path = target / name
            if entry.digest is None:
                path.mkdir(mode=0o700)
            else:
                with path.open("xb") as stream:
                    stream.write(archive.read(name))
            path.chmod(entry.mode)
    _verify(target, entries)


def _change_calendar(path):
    token = base64.b64encode(ICS)[:24]
    raw = path.read_bytes()
    require(raw.count(token) == 1, "Expected one base64 calendar body")
    path.write_bytes(raw.replace(token, b"A" + token[1:]))


def _change_ledger(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        require(db.execute("UPDATE ledger SET revision=revision+1").rowcount == 1, "Missing delivery")


def _controls(vault, checksum, entries, calendar):
    blocked = []
    for case, name, mutate in (
        ("missing_control", CONTROL, Path.unlink),
        ("missing_key_source", KEY, Path.unlink),
        ("lost_permissions", KEY, lambda path: path.chmod(entries[KEY].mode ^ 0o040)),
        ("attachment_drift", calendar, _change_calendar),
        ("mixed_checkpoint", UPSTREAM, _change_ledger),
    ):
        damaged = vault.parent / case
        _restore(vault, checksum, entries, damaged)
        mutate(damaged / name)
        if name == UPSTREAM:
            try:
                delivery.inspect(damaged)
            except ValueError:
                pass
            else:
                raise Failure("Mixed delivery point passed independent reconciliation")
        try:
            _verify(damaged, entries)
        except Failure:
            blocked.append(case)
        else:
            raise Failure("Damaged restore passed manifest verification")
    return blocked


def live(root, start, observe, doctor, *, expected):
    """The caller has joined the producer and stopped the CLI. Never start the original."""
    require(root.is_absolute() and isinstance(expected, dict) and expected, "Missing stopped SIM-01 reference")
    timing = {}

    def timed(label, callback, *args):
        before = monotonic_ns()
        result = callback(*args)
        timing[label] = (monotonic_ns() - before) / 1_000_000
        return result

    def read_only(copy):
        before = _manifest(copy)
        doctor(copy)
        require(_manifest(copy) == before, "Offline diagnosis changed data")

    def reopen(copy):
        with start(copy) as client:
            snapshot = observe(client, copy)
            require(snapshot == expected, "Recovered observations differ from the original")
        require(_stable(_manifest(copy)) == _stable(entries), "Stored SIM-01 files changed after restart")
        return snapshot

    with TemporaryDirectory(dir=root.parent, prefix="sim-restore-") as folder:
        vault, restored, rollback = (Path(folder) / n for n in ("point.zip", "restored", "rollback"))
        entries = timed("inventory", _manifest, root)
        calendar = timed("checkpoint", _checkpoint, root, entries)
        checksum = timed("backup", _backup, root, entries, vault)
        timed("restore", _restore, vault, checksum, entries, restored)
        timed("doctor", read_only, restored)
        snapshot = timed("first_start", reopen, restored)
        timed("restart", reopen, restored)
        settled = _manifest(restored)
        timed("rollback", _restore, vault, checksum, entries, rollback)
        timed("rollback_doctor", read_only, rollback)
        timed("rollback_start", reopen, rollback)
        blocked = _controls(vault, checksum, entries, calendar)
        require(_manifest(root) == entries and _archive_digest(vault) == checksum
                and _manifest(restored) == settled, "Original, backup or restored copy changed")
        sizes = [row.size for row in entries.values() if row.size is not None]
        return dict(task="T17.1", snapshot=snapshot, restored=True, restart_matches=True,
                    rollback_matches=True, source_unchanged=True, backup_unchanged=True,
                    backup=dict(files=len(sizes), directories=len(entries) - len(sizes), bytes=sum(sizes),
                                ics_sha256=sha256(ICS).hexdigest(), local_owner_and_modes_match=True),
                    doctor_read_only=True, blocked_controls=blocked, timing_ms=timing,
                    target_tested=False, release_approved=False, public_gate="keep_closed")
