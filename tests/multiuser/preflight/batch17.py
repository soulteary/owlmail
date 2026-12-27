"""Join the fixed SIM-01 inventory and recovery plan. Optionally check P02 files offline."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import check
import dispatch
import inventory_mock
import release_review
from rehearsal_common import FIXTURE_SHA256, require_mock


def _read_build(path, platform, revision, toolchain):
    # Only inspect build information. Do not launch either program or read Go workspace settings.
    result = subprocess.run(
        ["go", "version", "-m", "-json", str(path.resolve())], capture_output=True, timeout=30,
        env=dict(os.environ, GOTOOLCHAIN="local", GOWORK="off", GOENV="off", GOFLAGS="", GOPROXY="off"))
    if result.returncode:
        raise ValueError("Unreadable P02 program")
    info = json.loads(result.stdout)
    opts = {item["Key"]: item["Value"] for item in info["Settings"]}
    expected = {"GOOS": platform.split("/")[0], "GOARCH": "arm64", "CGO_ENABLED": "0",
                "vcs.revision": revision, "vcs.modified": "false", "-buildmode": "exe", "-trimpath": "true"}
    if (info["Path"] != "github.com/soulteary/owlmail/cmd/owlmail" or info["GoVersion"] != toolchain
            or opts.get("-tags") or any(opts.get(k) != v for k, v in expected.items())):
        raise ValueError("Unexpected executable metadata")


def _digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def verify_pair(folder, data):
    """Read the known output layout, never user-supplied filenames inside a manifest."""
    manifest = folder / "manifest.json"
    if folder.is_symlink() or manifest.is_symlink() or not manifest.is_file():
        raise ValueError("Missing private build directory")
    original = _digest(manifest)
    pair = check.read(manifest)
    # Pin all source inputs, flags, filenames, sizes and digests from two independent P02 builds.
    # A changed binary needs a fresh review, even if the replacement comes with a new manifest.
    if (release_review.digest(pair) != "adcfdd91f60fe4a3d26c55154b462875b7745cdf7fde5a32fd9d2b2c6601b591"
            or pair != check.read(check.HERE / "p02.v0.16.0.json")
            or pair["scenario"] != data["common"]["environment_ref"]
            or pair["run_ref"] != data["common"]["run_ref"]):
        raise ValueError("Mixed P02 sources or scope")
    builds = pair["builds"]
    # The historical fixture hashes must continue to identify text, never the executable pair.
    seen = set(check.MOCK_HASHES.values())
    verified = {}
    for role, build in builds.items():
        expected = {"linux/arm64", "darwin/arm64"}
        if (set(build["binaries"]) != expected or (folder / role).is_symlink()
                or build["version"] != "0.16.0-p02-" + role):
            raise ValueError("Missing P02 platform")
        verified[role] = {"commit": build["commit"], "sha256": {}}
        for platform, item in build["binaries"].items():
            name = role + "/owlmail-" + platform.replace("/", "-")
            path = folder / name
            if (item["file"] != name or not path.is_file() or path.is_symlink()
                    or item["vcs_modified"] is not False or path.stat().st_size != item["bytes"]
                    or item["sha256"] in seen or _digest(path) != item["sha256"]):
                raise ValueError("Mismatched P02 file")
            _read_build(path, platform, build["commit"], pair["toolchain"])
            verified[role]["sha256"][platform] = item["sha256"]
            seen.add(item["sha256"])
    if _digest(manifest) != original:
        raise ValueError("P02 manifest changed")
    return dict(status="local_files_checked", manifest_sha256=original, builds=verified,
                executed_by_checker=False, published=False, release_candidate_frozen=False)


def run(folder=None):
    data = check.read(check.HERE / "mock.json")
    require_mock(data)
    inventory = inventory_mock.run()
    review = release_review.run()
    for report in (inventory, review["tasks"]["T17.3"]):
        if (report["kind"] != "mock" or report["inventory_sha256"] != FIXTURE_SHA256
                or report["public_gate"] != "keep_closed"
                or any(report[k] != data["common"][k] for k in ("environment_ref", "config_ref", "run_ref"))
                or any(report[k] is not False for k in ("target_tested", "release_approved"))):
            raise ValueError("Wrong run or scope")
    prior = review["tasks"]
    decision = prior["T17.5"]
    if (decision["decision"] != "keep_public_gate_closed" or decision["human_signatures"]
            or decision["target"] != dict.fromkeys(("T02", "T16", "T17"), "not_signed")
            or decision["pilot_approved"] is not False or decision["public_release_approved"] is not False):
        raise ValueError("Unexpected historical decision")
    storage, restore = data["T17.0"], prior["T17.3"]
    locations = ("mail_root_ref", "control_ref", "backup_medium_ref", "restore_target_ref", "rollback_ref")
    if (restore["rollback"]["root_ref"] != storage["rollback_ref"]
            or len({storage[key] for key in locations}) != len(locations)):
        raise ValueError("Overlapping storage or wrong rollback")
    tasks = dict(inventory["tasks"])
    if (set(tasks) != {"T02.0", "T16.0"} or inventory["live_delivery"] is not False
            or inventory["pilot_approved"] is not False
            or any(r["target"]["status"] != "not_signed" for r in tasks.values())):
        raise ValueError("Unexpected target result")
    tasks["P01"] = dict(historical_decision=decision["decision"], target=decision["target"],
                         target_evidence_supplied=False, human_signatures=[])
    tasks["P02"] = verify_pair(folder, data) if folder is not None else {"status": "not_supplied"}
    tasks["T17.0"] = dict(
        target=dict(status="not_signed", remaining=restore["target_gaps"]),
        plan=storage, physical_storage_verified=False, timing_measured=False,
        text_fixtures=prior["T17.2"]["fixture_pair"],
        rehearsal=dict(timing=restore["timing"], blocked_controls=restore["blocked_controls"],
                       recovery_order=restore["recovery"]["order"], stop_order=restore["freeze"]["order"],
                       restart_matches=restore["restart_matches"], rollback_matches=restore["rollback_matches"],
                       delta_imported=restore["rollback"]["imported"]))
    return dict(inventory, tasks=tasks, pilot_approved=False, published=False)


def main(args):
    if args and (len(args) != 2 or args[0] != "--pair" or not args[1]):
        print("Usage: batch17.py [--pair LOCAL_BUILD_DIRECTORY]", file=sys.stderr)
        return 2
    try:
        return dispatch.cli([], lambda: run(Path(args[1]) if args else None))
    except subprocess.SubprocessError:
        print("Local build metadata check failed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
