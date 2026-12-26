#!/usr/bin/env python3
"""Run the local candidate checks as UID 1000 on a fresh, private engine volume."""
import argparse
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
    args = parser.parse_args()
    os.umask(0o077)
    name = "owlmail-lab-" + secrets.token_hex(10)
    image = name + ":checks"
    label = "io.owlmail.verification-run=" + name
    with tempfile.TemporaryDirectory(prefix="owlmail-volume-") as tmp:
        folder = Path(tmp)
        # Explicit files only. Credentials are created later inside the offline container.
        for path in ("tests/multiuser/candidate/lab.py", "tests/multiuser/candidate/verify.py",
                     "examples/multiuser/accounts.yaml.example", "openapi/multiuser.json", "openapi/multiuser.yaml"):
            target = folder / "src" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, target)
        for exe, source in (("candidate", args.candidate), ("gated", args.gated)):
            target = folder / "src" / exe
            shutil.copyfile(source, target)
            target.chmod(0o500)
        (folder / "Dockerfile").write_text(f"""FROM {BASE}
RUN apk add --no-cache openssl apache2-utils
WORKDIR /lab
COPY --chown=1000:1000 src/ /lab/
USER 1000:1000
ENTRYPOINT ["python3","-B","tests/multiuser/candidate/verify.py","--candidate","/lab/candidate","--gated","/lab/gated","--scratch","/state"]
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
                                "--tmpfs", "/tmp:mode=1777", "-v", mount, image], check=True, timeout=420)
            finally:
                if docker("ps", "-aq", "--filter", "label=" + label).strip():
                    docker("rm", "-f", name)
                if name.encode() in docker("volume", "ls", "-q", "--filter", "label=" + label).splitlines():
                    docker("volume", "rm", name)
        finally:
            docker("image", "rm", image)


if __name__ == "__main__":
    main()
