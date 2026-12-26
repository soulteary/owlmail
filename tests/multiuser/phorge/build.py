#!/usr/bin/env python3
"""Build the isolated Phorge test image from the U0 Git revisions."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE.parents[2] / "examples/multiuser/u0/versions.json").read_text())


def run(*args, cwd=None, env=None, timeout=300):
    return subprocess.run(args, cwd=cwd, env=env, stdout=subprocess.PIPE, check=True,
                          timeout=timeout).stdout.decode().strip()


def checkout(work, supplied, project):
    revision = PINS[project]
    if supplied:
        tree = supplied.resolve()
    else:
        tree = work / project
        run("git", "init", "-q", tree)
        run("git", "fetch", "--depth", "1", "https://github.com/soulteary/" + project + ".git",
            revision, cwd=tree)
        run("git", "checkout", "-q", "--detach", "FETCH_HEAD", cwd=tree)
    if (run("git", "rev-parse", "HEAD", cwd=tree) != revision or
            run("git", "status", "--porcelain", "--ignored", cwd=tree)):
        raise ValueError(f"expected a clean {project} checkout at {revision}")
    return tree


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True, type=Path, help="new scratch directory")
    parser.add_argument("--image", required=True, help="unique local image tag")
    parser.add_argument("--phorge", type=Path, help="optional clean, pinned source")
    parser.add_argument("--gorge", type=Path, help="optional clean, pinned source")
    opts = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*:[a-z0-9][a-z0-9._-]*", opts.image):
        parser.error("--image requires a local name and tag")
    work = opts.work.resolve()
    work.mkdir(mode=0o700, parents=True)
    phorge = checkout(work, opts.phorge, "phorge")
    gorge = checkout(work, opts.gorge, "gorge")
    # The parent lab uses umask 077. Keep the scratch root private, but let
    # the image's non-root user read this public, credential-free build tree.
    os.umask(0o022)
    context = work / "context"
    source = context / "source"
    source.mkdir(parents=True)
    archive = work / "phorge.tar"
    run("git", "archive", "-o", archive, "HEAD", cwd=phorge)
    run("tar", "-xf", archive, "-C", source)
    shutil.copyfile(HERE / "Dockerfile", context / "Dockerfile")
    lab = context / "lab"
    lab.mkdir()
    for name in ["configure.php", "control", "events.php"]:
        shutil.copyfile(HERE / name, lab / name)
    arch = run("docker", "version", "--format", "{{.Server.Arch}}")
    if arch not in ("amd64", "arm64"):
        parser.error("a native linux/amd64 or linux/arm64 Docker engine is required")
    binary = lab / "gorge-file-storage"
    env = dict(os.environ, GOOS="linux", GOARCH=arch, CGO_ENABLED="0", GOWORK="off", GOFLAGS="")
    run("go", "build", "-mod=readonly", "-trimpath", "-buildvcs=true", "-o", binary,
        "./cmd/gorge-file-storage", cwd=gorge / "go", env=env, timeout=600)
    info = run("go", "version", "-m", binary)
    if "vcs.revision=" + PINS["gorge"] not in info or "vcs.modified=false" not in info:
        raise ValueError("unexpected Gorge storage build")
    subprocess.run(["docker", "build", "--tag", opts.image, context], check=True, timeout=600)
    print(json.dumps({"image": opts.image, "phorge": PINS["phorge"], "gorge": PINS["gorge"]}))


if __name__ == "__main__":
    main()
