"""T17.3. Private cold checkpoint for an already stopped SIM-01 installation."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import stat
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import context19
import delivery
from lab import Failure, require
import recovery


# Only this lab's synthetic SMTP account and TLS key go in the separate store.
_MATERIALS = {recovery.KEY: "tls", "config/accounts.yaml": "account"}
_DATABASES = (recovery.CONTROL, recovery.UPSTREAM)


def _private(folder):
    require(folder.is_absolute() and not folder.is_symlink() and folder.is_dir()
            and stat.S_IMODE(folder.stat().st_mode) == 0o700, "Expected private SIM-01 directory")
    return folder.resolve(strict=True)


def _separate(first, second):
    require(first != second and first not in second.parents and second not in first.parents,
            "Overlapping SIM-01 locations")


def _checkpoint(root, entries):
    calendar = recovery._checkpoint(root, entries)
    require(all(entries[key].size for key in _MATERIALS), "Empty recovery material")
    for name in _DATABASES:
        with closing(sqlite3.connect((root / name).as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            require(db.execute("PRAGMA foreign_key_check").fetchone() is None,
                    "Inconsistent checkpoint relationships")
    recovery._verify(root, entries)
    return calendar


def _inventory_hash(entries):
    # No secret content, filenames or single-file hashes are published.
    public = [[name, entry.mode, entry.uid, entry.gid, entry.size,
               None if entry.digest is None else entry.digest.hex()]
              for name, entry in sorted(entries.items()) if name not in _MATERIALS]
    return sha256(json.dumps(public, separators=(",", ":")).encode()).hexdigest()


class _Vault:
    def __init__(self, root, storage, entries, calendar):
        self.root, self.storage = root, storage
        self._entries, self._calendar = entries, calendar
        self._archive = storage / "checkpoint.zip"
        self._materials = storage / "materials"
        self._targets = set()
        self._materials.mkdir(mode=0o700)
        with ZipFile(self._archive, "x") as archive:
            for name, entry in entries.items():
                if entry.digest is None:
                    continue
                payload = (root / name).read_bytes()
                require(sha256(payload).digest() == entry.digest, "Checkpoint moved during backup")
                if name in _MATERIALS:
                    path = self._materials / _MATERIALS[name]
                    with path.open("xb") as out:
                        out.write(payload)
                    path.chmod(0o400)
                else:
                    archive.writestr(name, payload)
        self._archive.chmod(0o400)
        self._saved = recovery._manifest(storage)
        self.verify()

    def verify(self):
        """Compare original, archive and material source to their private inventories."""
        recovery._verify(self.root, self._entries)
        recovery._verify(self.storage, self._saved)
        expected = [k for k, v in self._entries.items() if k not in _MATERIALS and v.digest is not None]
        with ZipFile(self._archive) as archive:
            require(sorted(archive.namelist()) == sorted(expected), "Wrong archived file set")
            for name in expected:
                require(sha256(archive.read(name)).digest() == self._entries[name].digest,
                        "Archived content changed")
        for name, filename in _MATERIALS.items():
            require(recovery._archive_digest(self._materials / filename) == self._entries[name].digest,
                    "Changed recovery material")

    def _copy(self, target, materials):
        # Never use archive entries as destination paths. The root must be new.
        target.mkdir(mode=0o700)
        with ZipFile(self._archive) as archive:
            for name, entry in self._entries.items():
                path = target / name
                if entry.digest is None:
                    if name != ".":
                        path.mkdir(mode=0o700)
                else:
                    if name in _MATERIALS:
                        source = materials / _MATERIALS[name]
                        require(source.is_file() and not source.is_symlink()
                                and recovery._archive_digest(source) == entry.digest, "Missing recovery material")
                        payload = source.read_bytes()
                    else:
                        payload = archive.read(name)
                    require(sha256(payload).digest() == entry.digest, "Damaged checkpoint payload")
                    with path.open("xb") as out:
                        out.write(payload)
                path.chmod(entry.mode)
        recovery._verify(target, self._entries)
        _checkpoint(target, self._entries)

    def restore(self, target):
        require(target.is_absolute() and not target.is_symlink() and not target.exists(),
                "Restore requires a new location")
        path = target.parent.resolve(strict=True) / target.name
        for other in (self.root, self.storage, *self._targets):
            _separate(path, other)
        self.verify()
        self._copy(path, self._materials)
        self._targets.add(path)
        self.verify()

    def controls(self):
        """Reject one independent damaged copy per scenario before any CLI can start."""
        blocked = []
        self.verify()
        with TemporaryDirectory(dir=self.storage.parent, prefix="sim01-controls-") as scratch:
            parent = Path(scratch)
            for case, name, mutate in (
                ("missing_control", recovery.CONTROL, Path.unlink),
                ("missing_key_source", recovery.KEY, None),
                ("lost_permissions", recovery.CONTROL, lambda p: p.chmod(p.stat().st_mode ^ 0o040)),
                ("attachment_drift", self._calendar, recovery._change_calendar),
                ("mixed_checkpoint", recovery.UPSTREAM, recovery._change_ledger),
            ):
                damaged = parent / case
                if mutate is None:
                    # Remove just the key from a private recovery source, not from the live vault.
                    incomplete = parent / "incomplete"
                    incomplete.mkdir(mode=0o700)
                    account = incomplete / "account"
                    account.write_bytes((self._materials / "account").read_bytes())
                    account.chmod(0o400)
                    try:
                        self._copy(damaged, incomplete)
                    except Failure as exc:
                        require(str(exc) == "Missing recovery material", "Unexpected checkpoint failure")
                    else:
                        raise Failure("Absent key source accepted")
                else:
                    self._copy(damaged, self._materials)
                    mutate(damaged / name)
                    if name == recovery.UPSTREAM:
                        try:
                            delivery.inspect(damaged)
                        except ValueError:
                            pass
                        else:
                            raise Failure("Different ledger revision accepted")
                    try:
                        recovery._verify(damaged, self._entries)
                    except Failure:
                        pass
                    else:
                        raise Failure("Damaged copy accepted")
                blocked.append(case)
        self.verify()
        return blocked

    def summary(self):
        self.verify()
        files = {name: v for name, v in self._entries.items() if v.digest is not None}
        return dict(files=len(files), directories=len(self._entries) - len(files),
                    bytes=sum(entry.size for entry in files.values()),
                    archive_files=len(files) - len(_MATERIALS), archive_bytes=self._archive.stat().st_size,
                    archive_sha256=recovery._archive_digest(self._archive).hex(),
                    manifest_sha256=_inventory_hash(self._entries), materials_files=len(_MATERIALS),
                    separate_materials=True, local_owner_and_modes_match=bool(self._targets),
                    source_unchanged=True, backup_unchanged=True, database_count=len(_DATABASES),
                    hidden_files=sum(any(part.startswith(".") for part in Path(k).parts) for k in files),
                    mail_files=len(list((self.root / "mail").glob("*.eml"))),
                    metadata_files=len(list((self.root / "mail/.owlmail-meta").glob("*.json"))))


def capture(root, storage):
    root, storage = _private(root), _private(storage)
    _separate(root, storage)
    require(not any(storage.iterdir()), "Expected empty SIM-01 vault")
    entries = recovery._manifest(root)
    return _Vault(root, storage, entries, _checkpoint(root, entries))
