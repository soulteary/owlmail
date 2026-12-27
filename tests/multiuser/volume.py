#!/usr/bin/env python3
"""Run the local candidate checks as UID 1000 on a fresh, private engine volume."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BASE = "python:3.13.9-alpine3.22@sha256:e5fa639e49b85986c4481e28faa2564b45aa8021413f31026c3856e5911618b1"


def docker(*args, timeout=90):
    return subprocess.run(["docker", *args], check=True, timeout=timeout, capture_output=True).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True, help="native Linux candidate executable")
    parser.add_argument("--gated", type=Path, required=True, help="native Linux gated executable")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sim-01", action="store_true", help="run the pinned P04 joint SIM-01 rehearsal")
    mode.add_argument("--explicit-only", action="store_true", help="exercise only the reviewed policy")
    args = parser.parse_args()
    os.umask(0o077)
    name = "owlmail-lab-" + secrets.token_hex(10)
    image = name + ":checks"
    label = "io.owlmail.verification-run=" + name
    with tempfile.TemporaryDirectory(prefix="owlmail-volume-") as tmp:
        folder = Path(tmp)
        # Explicit files only. Credentials are created later inside the offline container.
        paths = ["tests/multiuser/candidate/lab.py", "tests/multiuser/candidate/verify.py",
                 "examples/multiuser/accounts.yaml.example"]
        program = "tests/multiuser/candidate/verify.py"
        arguments = ["--scratch", "/state"]
        if args.sim_01:
            import sys
            sys.path.insert(0, str(ROOT / "tests/multiuser/rehearsal"))
            import loopback
            pins = loopback.hashes("linux/arm64")
            program = "tests/multiuser/rehearsal/run.py"
            arguments = []
            paths += ["tests/multiuser/" + suffix for suffix in (
                "candidate/verify_history.py", "native_delivery.py", "native_delivery.example.json",
                "preflight/mock.json", "preflight/target.example.json", "preflight/p02.v0.16.0.json",
                "preflight/sim-01.v0.16.0.json",
            )]
            paths.append("examples/multiuser/u0/versions.json")
            paths += ["tests/multiuser/preflight/" + module + ".py" for module in (
                "check", "delivery_mock", "delivery_review", "dispatch",
                "evidence", "faults_mock", "history", "history_mock", "identity_mock", "notifications_mock", "orchard",
                "participant_mock", "proxy_mock", "recovery_mock", "recycle_mock", "rehearsal_common",
                "rehearse", "release_review", "restore_mock", "scope_mock", "signoff",
            )]
            paths += ["tests/multiuser/rehearsal/" + module + ".py" for module in (
                "authority", "business", "calendar_delivery", "cold_checkpoint", "cold_delta",
                "cold_model", "cold_vault", "context19", "copy_history", "cross_review", "delivery",
                "decision_input", "decision_paths", "decision_stop", "maintainer",
                "delivery_decision", "delivery_roles", "identity", "withdrawal",
                "fault_inbox", "fault_ledger", "fault_review", "fault_transport", "faults", "freeze", "freeze_load",
                "loopback", "notification_store", "personal_notifications", "policy_matrix",
                "qa_identity", "qa_delivery", "qa_recovery",
                "participants", "reassignment", "recovery", "review_decision", "route_audit", "run", "scope_review",
            )]
        else:
            paths += ["openapi/multiuser.json", "openapi/multiuser.yaml"]
        for path in paths:
            target = folder / "src" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, target)
        for exe, source in (("candidate", args.candidate), ("gated", args.gated)):
            target = folder / "src" / exe
            shutil.copyfile(source, target)
            if args.sim_01 and hashlib.sha256(target.read_bytes()).hexdigest() != pins[exe]:
                parser.error("SIM-01 requires the pinned Linux ARM64 review and control programs")
            target.chmod(0o500)
        entry = ["python3", "-B", program, "--candidate", "/lab/candidate", "--gated", "/lab/gated", *arguments]
        (folder / "Dockerfile").write_text(f"""FROM {BASE}
RUN apk add --no-cache openssl apache2-utils
WORKDIR /lab
COPY --chown=1000:1000 src/ /lab/
USER 1000:1000
ENTRYPOINT {json.dumps(entry)}
""")
        docker("build", "--label", label, "-t", image, tmp, timeout=600)
        try:
            docker("volume", "create", "--label", label, name)
            mount = name + ":/state"
            try:
                docker("run", "--rm", "--network", "none", "--user", "0", "--read-only", "-v", mount,
                       "--entrypoint", "/bin/sh", image, "-ec", "chmod 700 /state; chown 1000:1000 /state")
                # No host ports, other peers, writable image layer or ambient service settings.
                subprocess.run(["docker", "run", "--rm", "--name", name, "--label", label, "--network", "none",
                                "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
                                "--tmpfs", "/tmp:mode=1777", "-v", mount,
                                *(["-e", "TMPDIR=/state"] if args.sim_01 else []), image,
                                *(["--explicit-only"] if args.explicit_only else [])], check=True, timeout=420)
            finally:
                if docker("ps", "-aq", "--filter", "label=" + label).strip():
                    docker("rm", "-f", name)
                if name.encode() in docker("volume", "ls", "-q", "--filter", "label=" + label).splitlines():
                    docker("volume", "rm", name)
        finally:
            docker("image", "rm", image)


if __name__ == "__main__":
    main()
