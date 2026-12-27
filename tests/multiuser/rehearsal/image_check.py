#!/usr/bin/env python3
"""T17.2. Native Linux ARM64 PID 1 checks for a local, private SIM-01 image."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

import context19
import image_check_oci
import lab
import loopback
from native_probe import COMMAND, require, validate_image


BASE = "7a87c23f9892877fb87a7154d59cf16ff610acb0367b45b38e3c59bdba777a90"
PYTHON = "052cb92092122a08c5f6bc22c9983b9bab843e9790a99e69e867e460d7346571"
PLATFORM = "linux/arm64"
EXPLICIT = ["--health-cmd", COMMAND, "--health-interval=30s", "--health-retries=3",
            "--health-start-period=5s", "--health-timeout=3s"]
COMMON = ["--pull=never", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges"]
PROBE = ["/app/owlmail", "healthcheck", "--container"]
START = ["-config=/state/config/settings.json", "-control-database=/state/control/registry.sqlite",
         "-system-smtp-accounts-file=/state/config/accounts.yaml", "-tls-cert=/state/config/cert.pem",
         "-tls-key=/state/config/key.pem", "-mail-directory=/state/mail", "-ip=127.0.0.1",
         "-web-ip=127.0.0.1", "-smtp=1025", "-smtps-port=1465", "-web=1080"]
INIT = """
from pathlib import Path
import json, os, sys
base = Path("/state")
os.umask(0o077)
for folder in ("mail", "control", "config"):
    (base / folder).mkdir()
for file, value in json.load(sys.stdin).items():
    (base / "config" / file).write_text(value)
for path in sorted(base.rglob("*"), reverse=True) + [base]:
    os.chown(path, 1000, 1000)
"""


def engine(*args, payload=None, timeout=50):
    result = subprocess.run(["podman", *args], input=None if payload is None else json.dumps(payload),
                            timeout=timeout, capture_output=True, text=True)
    require(result.returncode == 0, "Podman operation failed: " + args[0])
    return result.stdout.strip()


def scheduled(state, previous):
    require(state["Running"] is True, "Service exited")
    info = state.get("Health") or state.get("Healthcheck") or {}
    phase = info.get("Status")
    require(phase in ("starting", "healthy"), "Missing or unhealthy scheduled probe")
    logs = info.get("Log", [])
    if phase == "healthy" and logs:
        row = logs[-1]
        if row["ExitCode"] == 0 and row["Start"] != previous and row["Start"]:
            return row["Start"]
    return None


def check_container(info, image, volume):
    require(info["Image"].split(":")[-1] == image and info["HostConfig"]["ReadonlyRootfs"] is True,
            "Unexpected program or mutable root")
    mounts = [m for m in info["Mounts"] if m["Type"] != "tmpfs"]
    require(len(mounts) == 1 and mounts[0]["Type"] == "volume" and mounts[0]["Name"] == volume
            and mounts[0]["Destination"] == "/state" and mounts[0]["RW"] is True
            and info["HostConfig"]["NetworkMode"] == "none",
            "Unexpected mounts or networking")


def _cycles(image, volume, container, client):
    previous = None
    observations = []
    for cycle in (0, 1):
        engine("start", container)
        end = time.monotonic() + 105
        while True:
            info = json.loads(engine("inspect", container))[0]
            check_container(info, image, volume)
            current = scheduled(info["State"], previous)
            if current:
                previous = current
                break
            require(time.monotonic() < end, "Scheduled probe did not run")
            time.sleep(1)

        def execute(*args):
            return engine("exec", container, *args)

        def healthy():
            execute(*PROBE)
            execute(*PROBE, "--ready")

        require(execute("sh", "-ec", "readlink /proc/1/exe; id -u; id -g").splitlines()
                == ["/app/owlmail", "1000", "1000"], "PID 1 or runtime identity changed")
        healthy()
        if cycle == 0:
            execute("chmod", "500", "/state/mail")
            execute("sh", "-ec", """
                for i in $(seq 1 30); do
                    code=0
                    /app/owlmail healthcheck --container --ready >/dev/null 2>&1 || code=$?
                    if [ "$code" = 1 ]; then exec /app/owlmail healthcheck --container; fi
                    [ "$code" = 0 ] || exit 2
                    sleep 1
                done
                exit 1
            """)
            execute("chmod", "700", "/state/mail")
            execute("sh", "-ec", """
                for i in $(seq 1 30); do
                    /app/owlmail healthcheck --container --ready && exit 0
                    sleep 1
                done
                exit 1
            """)
            healthy()
        # The client shares only this container's loopback. No published ports or state mount.
        script = context19.HERE / "image_check_client.py"
        received = engine("run", "--rm", "-i", *COMMON, "--network=container:" + container,
                          "--user=1000:1000", PYTHON, "python3", "-B", "-c", script.read_text(),
                          payload=dict(client, before=cycle))
        row = json.loads(received)
        require(row == dict(before=cycle, first_user=0, second_user=cycle + 1, verified_bytes=cycle + 1),
                "Unexpected receipt counts")
        observations.append(row)
        healthy()
        engine("stop", "-t", "15", container)
        state = json.loads(engine("inspect", container))[0]["State"]
        require(state["Running"] is False and state["ExitCode"] == 0, "Unclean stop")
    return observations


def probe(image, explicit):
    with tempfile.TemporaryDirectory(prefix="sim01-container-") as scratch:
        root = Path(scratch) / "lab"
        password = lab.prepare(root, **{"claim-policy": "explicit-history", "pending-cleanup-interval": "1h"})
        config = {p.name: p.read_text() for p in (root / "config").iterdir()}
        client = dict(password=password, certificate=config["cert.pem"])
        name = "owlmail-sim01-" + secrets.token_hex(10)
        label = "io.owlmail.image-rehearsal=" + name
        engine("volume", "create", "--label", label, name)
        mount = name + ":/state"
        try:
            engine("run", "--rm", "-i", *COMMON, "--network=none", "--cap-add=CHOWN", "--user=0",
                   "-v", mount, PYTHON, "python3", "-B", "-c", INIT, payload=config)
            flags = EXPLICIT if explicit else []
            container = engine("create", *COMMON, "--network=none", "--label", label, "--tmpfs=/tmp:mode=1777",
                               "-v", mount, *flags, image, *START)
            require(re.fullmatch(r"[a-f0-9]{64}", container), "Bad temporary container ID")
            try:
                program = Path(scratch) / "program"
                engine("cp", container + ":/app/owlmail", str(program))
                require(sha256(program.read_bytes()).hexdigest() == loopback.hashes(PLATFORM)["candidate"],
                        "Unexpected image program")
                observations = _cycles(image, name, container, client)
            finally:
                engine("rm", "--force", container)
        finally:
            engine("volume", "rm", name)
        require(not engine("ps", "-aq", "--filter", "label=" + label)
                and not engine("volume", "ls", "-q", "--filter", "label=" + label), "Lab resources remain")
    return dict(mode="explicit" if explicit else "default", uid=1000, gid=1000, pid1=PROBE[0],
                automatic_runs_verified=2, clean_stops=2, restart=True, manual_liveness=True,
                manual_readiness=True, readonly_not_ready=True, readonly_live=True, writable_recovered=True,
                network="none", readonly_root=True, resources_removed=True, receipts=observations)
def run(candidate, layout):
    context19.load()
    require(not layout.exists(), "Choose a new private layout directory")
    expected = loopback.hashes(PLATFORM)["candidate"]
    require(sha256(candidate.read_bytes()).hexdigest() == expected, "Use only the fixed P04 Linux binary")
    host = engine("info", "--format", "{{.Host.OS}}/{{.Host.Arch}}")
    version = engine("info", "--format", "{{.Version.Version}}")
    require(host == PLATFORM and platform.machine().lower() in ("arm64", "aarch64"), "Native ARM64 required")
    with tempfile.TemporaryDirectory(prefix="sim01-oci-") as scratch:
        root = Path(scratch)
        context = root / "build"
        context.mkdir()
        shutil.copyfile(candidate, context / "owlmail")
        (context / "owlmail").chmod(0o755)
        require(sha256((context / "owlmail").read_bytes()).hexdigest() == expected, "Changed review binary")
        tag = "localhost/owlmail-sim01-" + secrets.token_hex(12) + ":local"
        (context / "Dockerfile").write_text(f"""FROM {BASE}
COPY --chown=1000:1000 owlmail /app/owlmail
LABEL org.opencontainers.image.version=0.16.0-p04-review org.opencontainers.image.title=owlmail-local-review
LABEL org.opencontainers.image.revision=SIM-01-uncommitted org.opencontainers.image.created={time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
LABEL io.owlmail.sim01.program={expected}
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 CMD {COMMAND}
""")
        engine("build", "--pull=never", "--network=none", "--format=docker", "--no-cache", "-t", tag,
               str(context), timeout=180)
        try:
            info = json.loads(engine("image", "inspect", tag))[0]
            image = info["Id"].removeprefix("sha256:")
            ident = "sha256:" + image
            metadata = validate_image(ident, expected, platform.machine(), host, info, False)
            archive = root / "image.tar"
            engine("save", "--format=docker-archive", "--quiet", "-o", str(archive), image, timeout=180)
            frozen = image_check_oci.freeze(archive, root / "layout", ident, info["RootFS"]["Layers"])
            with ThreadPoolExecutor(max_workers=2) as pool:
                jobs = {key: pool.submit(probe, image, key == "explicit") for key in ("default", "explicit")}
                results = {key: job.result() for key, job in jobs.items()}
            shutil.copytree(root / "layout", layout)
            require(frozen == image_check_oci.verify(layout, frozen["index_digest"]), "Final layout changed")
        finally:
            engine("image", "rm", tag)
    return dict(task="T17.2", kind="mock", run_ref="SIM-01", config_ref="SIM-Config1", policy="explicit-history",
                engine="podman", engine_version=version, base_id="sha256:" + BASE, client_id="sha256:" + PYTHON,
                image_id=metadata["image_id"], engine_manifest_digest=info["Digest"], image_tag_removed=True,
                oci=frozen, probes=results, target_tested=False, pilot_approved=False,
                release_approved=False, published=False, public_gate="keep_closed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layout", type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--candidate", type=Path)
    action.add_argument("--verify-index")
    args = parser.parse_args()
    try:
        if args.candidate is None:
            result = image_check_oci.verify(args.layout, args.verify_index)
        else:
            result = run(args.candidate, args.layout)
        print(json.dumps(result, indent=2, sort_keys=True))
    except Exception:
        print("SIM-01 image verification failed. Check pins, private paths and native engine.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
