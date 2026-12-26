"""T17.1: local files for the fixed SIM-01 scenario. Never build or run a product."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory

from rehearsal_common import require_mock
from delivery_mock import COPY, ICS
from orchard import rehearsal_state

CALENDAR = "SIM-Mail/SIM-Copy-B-01.ics"


def _json(value):
    return json.dumps(value, sort_keys=True).encode()


def _write(path, content, mode=0o600):
    with path.open("xb") as stream:
        stream.write(content)
    path.chmod(mode)


def _check(condition, reason):
    if not condition:
        raise ValueError(reason)


def _artifacts(folder, row):
    result = {"source": "ASCII literals without newline", "builder_ref": row["builder_ref"],
              "platform_label": row["platform"], "build_only": True, "executable": False,
              "product_built": False, "published": False, "oci": False}
    for role in ("candidate", "gated"):
        path = folder / (role + ".txt")
        digest = sha256(path.read_bytes()).hexdigest()
        _check(digest == row[role + "_sha256"] and stat.S_IMODE(path.stat().st_mode) == 0o400,
               "Mock artifact drift")
        result[role + "_sha256"] = digest
    return result


def _layout(root):
    root.mkdir(mode=0o700)
    for group in ("SIM-Mail", "SIM-Control"):
        (root / group).mkdir(mode=0o700)


def _seed(source, state, payload):
    _layout(source)
    _write(source / "SIM-Control/state.json", _json(state))
    _write(source / CALENDAR, payload.ics)
    for name in state["messages"]:
        content = payload.body if name == COPY else ("Mock content for " + name).encode()
        _write(source / "SIM-Mail" / name, content)
    # Every writer has closed before the first manifest is taken.


def _manifest(root):
    manifest = {}
    for path in [root, *root.rglob("*")]:
        info = path.lstat()
        mode = stat.S_IMODE(info.st_mode)
        if stat.S_ISDIR(info.st_mode):
            _check(mode == 0o700 and path in (root, root / "SIM-Mail", root / "SIM-Control"),
                   "Unexpected directory or permissions")
            continue
        _check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and mode == 0o600,
               "Unexpected file or permissions")
        manifest[path.relative_to(root).as_posix()] = {
            "size": info.st_size, "mode": mode, "sha256": sha256(path.read_bytes()).hexdigest()}
    return manifest


def _backup(source, vault, manifest):
    # A tiny, self-contained text archive. The expected manifest stays outside it.
    # Preserve the calendar's CRLF bytes across all hosts.
    files = {name: (source / name).read_bytes().decode("ascii") for name in manifest}
    payload = _json({"manifest": manifest, "files": files})
    _check(_manifest(source) == manifest, "Source changed during freeze")
    _write(vault, payload, 0o400)
    return sha256(payload).hexdigest()


def _restore(vault, digest, manifest, target):
    _check(not target.exists() and not target.is_symlink(), "Restore requires a new location")
    payload = vault.read_bytes()
    _check(sha256(payload).hexdigest() == digest and stat.S_IMODE(vault.stat().st_mode) == 0o400,
           "Backup changed")
    archive = json.loads(payload)
    _check(archive["manifest"] == manifest and archive["files"].keys() == manifest.keys(),
           "Backup manifest mismatch")
    _layout(target)
    for name in manifest:
        _write(target / name, archive["files"][name].encode("ascii"), manifest[name]["mode"])


def _reopen(root, manifest):
    _check(_manifest(root) == manifest, "Restored file set or content changed")
    state = json.loads((root / "SIM-Control/state.json").read_bytes())
    for name, msg in state["messages"].items():
        _check(msg["sha256"] == manifest["SIM-Mail/" + name]["sha256"], "Message digest mismatch")
    return state


def _timing(row, checkpoint=120, incident=120, accepted=720, resumed=840):
    """Scripted seconds from write freeze, independent of host performance."""
    start, end = (datetime.strptime(row[key], "%Y-%m-%dT%H:%M:%SZ")
                  for key in ("freeze_start_utc", "freeze_end_utc"))
    window = int((end - start).total_seconds())
    _check(0 <= checkpoint <= incident <= accepted <= resumed <= window, "Freeze window exceeded")
    rpo, rto = incident - checkpoint, accepted - incident
    _check(rpo <= row["rpo_seconds"] and rto <= row["rto_seconds"], "Recovery target missed")
    return {"clock": "simulated", "rpo_seconds": rpo, "rto_seconds": rto,
            "freeze_seconds": resumed, "window_seconds": window,
            "rpo_target_seconds": row["rpo_seconds"], "rto_target_seconds": row["rto_seconds"]}


def run(data, state, payload):
    require_mock(data)
    # Pin all filenames, content and ownership to the bundled in-memory reference.
    _check(_json(state) == _json(rehearsal_state(data)), "Unexpected SIM-01 state")
    _check(payload.ics == ICS and sha256(payload.body).hexdigest() == state["messages"][COPY]["sha256"],
           "Received mock content changed")
    row = data["T17.0"]
    with TemporaryDirectory(prefix="orchard-recovery-") as temp:
        root = Path(temp)
        source, vault = root / "source", root / row["backup_medium_ref"]
        target, rollback = root / row["restore_target_ref"], root / row["rollback_ref"]
        for role in ("candidate", "gated"):
            _write(root / (role + ".txt"), ("SIM-" + role).encode("ascii"), 0o400)
        artifacts = _artifacts(root, row)
        _seed(source, state, payload)
        manifest = _manifest(source)
        digest = _backup(source, vault, manifest)
        _restore(vault, digest, manifest, target)
        restored = _reopen(target, manifest)
        restarted = _reopen(target, manifest)
        ics_digest = sha256((target / CALENDAR).read_bytes()).hexdigest()
        _check(ics_digest == sha256(ICS).hexdigest(), "Calendar attachment mismatch")
        _restore(vault, digest, manifest, rollback)
        reverted = _reopen(rollback, manifest)
        _check(state == restored == restarted == reverted, "State reconciliation failed")
        _check(_manifest(source) == manifest and sha256(vault.read_bytes()).hexdigest() == digest,
               "Source or backup changed")
        _check(_artifacts(root, row) == artifacts, "Artifacts changed during rehearsal")
        tracked = sum(item["copy_id"] in restarted["messages"] for item in restarted["ledger"].values())
        _check(len(restarted["messages"]) == 7 and tracked == 1, "Delivery checkpoint mismatch")
        return {
            "kind": "mock", "scope": "Temporary files and simulated time only. No product or target access.",
            "messages": len(restarted["messages"]), "delivery_records": len(restarted["ledger"]),
            "tracked_copies": tracked, "restored": True, "restart_matches": True, "rollback_matches": True,
            "artifacts": dict(artifacts, run_ref=data["common"]["run_ref"],
                              config_ref=data["common"]["config_ref"], manifest_ref=row["manifest_ref"]),
            "backup": {"files": len(manifest), "ics_sha256": ics_digest,
                       "manifest_sha256": sha256(_json(manifest)).hexdigest(),
                       "archive_sha256": digest, "restored_state_sha256": sha256(_json(restarted)).hexdigest(),
                       "source_unchanged": True, "backup_unchanged": True, "permissions_match": True},
            "timing": _timing(row), "timing_measured": False,
        }
