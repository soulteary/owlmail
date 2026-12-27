"""Read-only SIM-01 CLI inventory. No executable is started and no target input is accepted."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

import context19
import freeze
from lab import Failure, require
import loopback
from signoff import _digest
from verify import digest


def metadata(raw, platform, role):
    """Read Go build settings separately from the expected build recipe."""
    rows = raw["Settings"]
    settings = {row["Key"]: row["Value"] for row in rows}
    contract = freeze.profile()
    require(platform in freeze.TARGETS and role in ("candidate", "gated") and len(rows) == len(settings)
            and raw["Path"] == "github.com/soulteary/owlmail/cmd/owlmail"
            and raw["Main"]["Path"] == "github.com/soulteary/owlmail" and raw["GoVersion"] == contract["go"],
            "Unexpected SIM-01 build")
    expected = {"GOOS": platform.split("/")[0], "GOARCH": "arm64", "GOARM64": "v8.0", "CGO_ENABLED": "0",
                "-buildmode": "exe", "-compiler": "gc", "-trimpath": "true"}
    if role == "gated":
        expected.update({"vcs": "git", "vcs.revision": contract["control_commit"], "vcs.modified": "false",
                         "vcs.time": "2026-12-26T16:23:25Z"})
    # The P02 tag checkout carries a Go module pseudo-version. The lab
    # candidate was built with VCS stamping disabled in a source archive.
    version = "(devel)" if role == "candidate" else "v0.15.7-0.20261226162325-2f569bb62473"
    require(settings == expected and raw["Main"].get("Version") == version, "Wrong platform, source or flags")
    return dict(go=raw["GoVersion"], package=raw["Path"], settings=expected, metadata_sha256=_digest(raw))


def inventory(platform, candidate, gated):
    require(context19.load()["common"]["run_ref"] == "SIM-01", "Only SIM-01")
    pair = loopback.hashes(platform)
    files = {"candidate": candidate, "gated": gated}
    for role, path in files.items():
        require(path.is_file() and not path.is_symlink() and digest(path) == pair[role], "Wrong lab pair")
    programs = {}
    for role, path in files.items():
        cmd = ["go", "version", "-m", "-json", str(path.resolve())]
        result = subprocess.run(cmd, check=True, timeout=30, capture_output=True,
                                env=dict(os.environ, GOENV="off", GOWORK="off", GOFLAGS="", GOPROXY="off",
                                         GOTOOLCHAIN="local", GOTELEMETRY="off"))
        info = metadata(json.loads(result.stdout), platform, role)
        programs[role] = dict(info, sha256=pair[role], size=path.stat().st_size)
    require(all(digest(path) == pair[role] for role, path in files.items()), "Program changed while reading")
    return dict(task="T17.2", kind="mock", platform=platform, run_ref="SIM-01", programs=programs,
                build_profile_sha256=_digest(freeze.profile()), public_gate="keep_closed",
                execution_tested=False, target_tested=False, published=False, release_candidate_frozen=False)


def main(args):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--platform", choices=freeze.TARGETS, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--gated", type=Path, required=True)
    options = parser.parse_args(args)
    try:
        report = inventory(options.platform, options.candidate, options.gated)
    except (Failure, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        print("SIM-01 lab program verification failed.", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
