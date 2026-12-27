#!/usr/bin/env python3
"""Exercise a local immutable CLI image on a native engine with disposable SIM-01 inputs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import time

from candidate import lab

COMMAND = "/app/owlmail healthcheck --container"
DIGEST = r"sha256:[0-9a-f]{64}"
ARCHES = {"aarch64": "arm64", "arm64": "arm64", "amd64": "amd64", "x86_64": "amd64"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate_image(image, digest, host, engine, record, explicit, review_commit=None):
    require(re.fullmatch(r"(?:[a-z0-9][a-z0-9._:/-]*@)?" + DIGEST, image)
            and re.fullmatch(r"[0-9a-f]{64}", digest), "immutable image and binary digest required")
    arch = ARCHES.get(host.lower())
    os_name, _, cpu = engine.lower().partition("/")
    require(arch and os_name == "linux" and arch == ARCHES.get(cpu)
            and record["Os"] == "linux" and record["Architecture"] == arch, "cross-platform execution")
    ident = record["Id"]
    if not ident.startswith("sha256:"):
        ident = "sha256:" + ident
    require(re.fullmatch(DIGEST, ident) and (image == ident or
            ("@" in image and image in (record.get("RepoDigests") or []))), "image reference mismatch")
    config = record["Config"]
    require(config.get("Entrypoint") == ["/app/owlmail"] and not config.get("Volumes")
            and config.get("User") in ("owlmail", "1000", "1000:1000"), "packaging mismatch")
    if review_commit is not None:
        version = (Path(__file__).resolve().parents[2] / "VERSION").read_text().strip()
        labels = config.get("Labels") or {}
        require(re.fullmatch("[a-f0-9]{40}", review_commit) and version
                and labels.get("org.opencontainers.image.revision") == review_commit
                and labels.get("org.opencontainers.image.version") == version,
                "reviewed commit or image version mismatch")
    health = config.get("Healthcheck") or record.get("Healthcheck") or {}
    require(explicit or health, "missing packaged probe")
    if health:
        require(health.get("Test") in (["CMD-SHELL", COMMAND], ["CMD", *COMMAND.split()])
                and health.get("Interval") == 30000000000 and health.get("Timeout") == 3000000000
                and health.get("StartPeriod") == 5000000000 and health.get("Retries") == 3,
                "packaged probe drift")
    return dict(platform="linux/" + arch, image_id=ident, binary_sha256=digest,
                review_labels_checked=review_commit is not None,
                packaged_metadata=bool(health), probe="explicit" if explicit else "default")


def check_state(info, ident):
    require(info["Image"].split(":")[-1] == ident.split(":")[-1] and not info.get("Mounts")
            and info["State"]["Running"] is True, "unexpected image, mounts or startup failure")
    state = info["State"]
    health = state.get("Health") or state.get("Healthcheck") or {}
    require(health.get("Status") in ("starting", "healthy"), "automatic probe missing or unhealthy")
    return (health["Status"] == "healthy" and bool(health.get("Log"))
            and health["Log"][-1].get("ExitCode") == 0)


def run(args, root):
    def engine(*parts):
        proc = subprocess.run([args.engine, *parts], text=True, capture_output=True, timeout=45)
        require(proc.returncode == 0, "engine failed at " + parts[0])
        return proc.stdout.strip()

    require(re.fullmatch(r"(?:[a-z0-9][a-z0-9._:/-]*@)?" + DIGEST, args.image), "use an immutable image")
    podman = args.engine == "podman"
    require(not args.explicit_health or podman, "explicit probe is for Podman comparison only")
    image = args.image[7:] if podman and args.image.startswith("sha256:") else args.image
    info = engine("info", "--format", "{{.Host.OS}}/{{.Host.Arch}}" if podman else "{{.OSType}}/{{.Architecture}}")
    result = validate_image(args.image, args.binary_sha256, platform.machine(), info,
                            json.loads(engine("image", "inspect", image))[0], args.explicit_health, args.review_commit)
    lab.prepare(root / "lab", **{"claim-policy": "explicit-history"})
    config = root / "lab/config"
    # Only this disposable directory is copied, never a developer's settings or a volume.
    config.chmod(0o755)
    for path in config.iterdir():
        path.chmod(0o644)
    flags = ["--health-cmd", COMMAND, "--health-interval=30s", "--health-retries=3",
             "--health-start-period=5s", "--health-timeout=3s"] if args.explicit_health else []
    container = engine("create", "--pull=never", "--network=none", "--cap-drop=ALL",
                       "--security-opt=no-new-privileges", *flags, image,
                       "-config=/tmp/sim/settings.json", "-control-database=/app/control.sqlite",
                       "-system-smtp-accounts-file=/tmp/sim/accounts.yaml", "-tls-cert=/tmp/sim/cert.pem",
                       "-tls-key=/tmp/sim/key.pem", "-mail-directory=/app/mail",
                       "-ip=127.0.0.1", "-web-ip=127.0.0.1", "-smtp=1025", "-web=1080")
    require(re.fullmatch(r"[a-f0-9]{64}", container), "missing disposable container ID")

    def inspect():
        return json.loads(engine("inspect", container))[0]

    def automatic():
        return check_state(inspect(), result["image_id"])

    def execute(*parts):
        return engine("exec", container, *parts)

    def probes():
        execute("/app/owlmail", "healthcheck", "--container")
        execute("/app/owlmail", "healthcheck", "--container", "--ready")
        require(execute("sh", "-ec", 'readlink /proc/1/exe; id -u; id -g').splitlines()
                == ["/app/owlmail", "1000", "1000"], "unexpected PID 1 or uid/gid")
        settings = json.loads(execute("wget", "-qO-", "--header=X-Auth-User: local-a",
                                      "http://127.0.0.1:1080/api/v1/settings"))
        require(settings.get("mode") == "multiuser", "personal API did not serve multiuser mode")

    try:
        engine("cp", container + ":/app/owlmail", str(root / "program"))
        require(sha256((root / "program").read_bytes()).hexdigest() == args.binary_sha256,
                "unexpected packaged program")
        engine("cp", str(config), container + ":/tmp/sim")
        engine("start", container)
        lab.wait_until(automatic, "automatic packaged health", timeout=105)
        probes()
        execute("chmod", "500", "/app/mail")
        # Only a failed readiness check can be expected here. Liveness must still succeed.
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
        execute("chmod", "700", "/app/mail")
        execute("sh", "-ec", """
            for i in $(seq 1 30); do
                /app/owlmail healthcheck --container --ready && exit 0
                sleep 1
            done
            exit 1
        """)
        engine("stop", "-t", "15", container)
        state = inspect()["State"]
        require(not state["Running"] and state["ExitCode"] == 0, "unclean stop")
        engine("start", container)
        lab.wait_until(automatic, "automatic health after restart", timeout=105)
        probes()
        result.update(pid1="/app/owlmail", uid=1000, gid=1000, automatic=True, restart=True,
                      writable_recovered=True, readonly_not_ready=True, personal_api=True,
                      liveness=True, readiness=True, kind="mock", release_approved=False, target_tested=False)
    finally:
        engine("rm", "--force", container)
    return dict(result, container_removed=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--binary-sha256", required=True)
    parser.add_argument("--review-commit", help="require matching OCI revision and checkout VERSION labels")
    parser.add_argument("--engine", choices=("docker", "podman"), default="docker")
    parser.add_argument("--explicit-health", action="store_true")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="owlmail-probe-") as scratch:
            report = run(args, Path(scratch))
        print(json.dumps(report, sort_keys=True))
    except (ValueError, lab.Failure) as error:
        print("Probe rejected:", error, file=sys.stderr)
        return 1
    except (OSError, KeyError, IndexError, TypeError, subprocess.SubprocessError):
        print("Check the local engine, image metadata and probe dependencies.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
