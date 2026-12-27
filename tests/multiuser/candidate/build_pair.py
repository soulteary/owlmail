"""Build SIM-01 binaries from the pinned OwlMail tag in an offline scratch repo."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[3]
SOURCE = dict(tag="v0.16.0", tag_object="4a1fcede12d638b6eef4a63bd0b5d86295df4754",
              commit="2f569bb624733afa58758d91e919e7a80231c613", tree="693f1c59af2886fe2a4b7a5513635483f88e7b5f")
STAMP = "2026-12-26T16:36:55Z"  # tagger time, independent of the wall clock
TOOLCHAIN = "go1.27.5"
MODE = "internal/config/mode.go"
PLATFORMS = ("darwin/arm64", "linux/arm64")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def environment():
    keep = ("PATH", "HOME", "TMPDIR", "GOROOT", "GOPATH", "GOCACHE", "GOMODCACHE", "GOMAXPROCS")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="file",
               GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1",
               GOPROXY="off", GOVCS="*:off", GOENV="off", GOTOOLCHAIN="local", GOWORK="off",
               GOTELEMETRY="off", CGO_ENABLED="0")
    for role in ("AUTHOR", "COMMITTER"):
        env[f"GIT_{role}_NAME"] = "OwlMail SIM-01"
        env[f"GIT_{role}_EMAIL"] = "lab@example.test"
        env[f"GIT_{role}_DATE"] = STAMP
    return env


def run(cwd, *args, **extra):
    return subprocess.check_output(args, cwd=cwd, env=dict(environment(), **extra), text=True).strip()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def checkout(repo):
    # Fetch the tag from local storage only. Do not borrow the caller's index,
    # dirty files, hooks, branch, remotes, credentials or configured filters.
    tag = "refs/tags/" + SOURCE["tag"]
    run(repo, "git", "init", "-q", "--template=", "--initial-branch=sim")
    run(repo, "git", "fetch", "-q", "--no-tags", "--depth=1", str(ROOT), f"{tag}:{tag}")
    for key, suffix in (("tag_object", "^{tag}"), ("commit", "^{commit}"), ("tree", "^{tree}")):
        require(run(repo, "git", "rev-parse", tag + suffix) == SOURCE[key], "Unexpected local v0.16.0 tag")
    run(repo, "git", "checkout", "-q", "--detach", SOURCE["commit"])
    require(run(repo, "go", "env", "GOVERSION") == TOOLCHAIN, "Use Go 1.27.5")
    run(repo, "go", "mod", "verify")


def prepare_candidate(repo):
    # Reproduce the reviewed one-file experiment only inside the scratch clone.
    require(repo.name == "src" and repo.parent.name.startswith(".p02-") and
            repo.resolve() != ROOT and ROOT not in repo.resolve().parents, "Expected a private scratch repository")
    path = repo / MODE
    require(digest(path) == "819ebe6465ee80a2bd11ae41f7b3852a0c8b63011bc3c017c9877b4840baba32",
            "Unexpected gate source")
    prefix = path.read_bytes().split(b"// ValidateModeRuntime", 1)[0]
    content = prefix + b"""// ValidateModeRuntime applies all declarative checks before listening.
func ValidateModeRuntime(cfg *Config) error {
\treturn ValidateMode(cfg)
}
"""
    require(sha256(content).hexdigest() == "4c50363c68cc3948a0a90b073446481aa83d872f3a090ba90e8c5c20429471ad",
            "Unexpected candidate source")
    path.write_bytes(content)
    run(repo, "git", "add", "--", MODE)
    tree = run(repo, "git", "write-tree")
    require(tree == "632b3917e74467d5ee651bc6b4bdd79f2ed6220e", "Unexpected candidate tree")
    require(run(repo, "git", "diff", "--name-only", SOURCE["tree"], tree) == MODE, "Unexpected tree change")
    revision = run(repo, "git", "commit-tree", tree, "-p", SOURCE["commit"], "-m", "SIM-01 isolated CLI review")
    run(repo, "git", "checkout", "-q", "--detach", revision)
    diff = run(repo, "git", "diff", "--full-index", SOURCE["commit"], revision, "--", MODE)
    return dict(changed_files=[MODE], diff_sha256=sha256((diff + "\n").encode()).hexdigest())


def verify_metadata(info, platform, commit):
    require(info.partition("\n")[0].endswith(": " + TOOLCHAIN)
            and "\n\tpath\tgithub.com/soulteary/owlmail/cmd/owlmail\n" in info, "Unexpected CLI or compiler")
    values = {}
    for line in info.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0] == "build" and "=" in parts[1]:
            key, value = parts[1].split("=", 1)
            values[key] = value
    system, arch = platform.split("/")
    expected = {"GOOS": system, "GOARCH": arch, "CGO_ENABLED": "0", "vcs": "git", "-trimpath": "true",
                "vcs.revision": commit, "vcs.modified": "false"}
    require(all(values.get(k) == v for k, v in expected.items()) and "-tags" not in values,
            "Binary metadata does not match the selected source and platform")


def build(repo, stage, role):
    details = prepare_candidate(repo) if role == "candidate" else dict(changed_files=[])
    commit = run(repo, "git", "rev-parse", "HEAD")
    version = "0.16.0-p02-" + role
    ld = "-s -w"
    for key, value in dict(Version=version, Commit=commit, BuildDate=STAMP, Branch="SIM-01").items():
        ld += f" -X github.com/soulteary/version-kit/v4.{key}={value}"
    binaries = {}
    (stage / role).mkdir(mode=0o700)
    for platform in PLATFORMS:
        system, arch = platform.split("/")
        relative = f"{role}/owlmail-{system}-{arch}"
        path = stage / relative
        flags = ld + (" -extldflags=-static" if system == "linux" else "")
        args = ["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=true", "-installsuffix", "cgo",
                "-ldflags", flags, "-o"]
        print("Building", role, platform, flush=True)
        run(repo, *args, str(path), "./cmd/owlmail", GOOS=system, GOARCH=arch)
        verify_metadata(run(repo, "go", "version", "-m", str(path)), platform, commit)
        path.chmod(0o700)
        binaries[platform] = dict(file=relative, bytes=path.stat().st_size, sha256=digest(path),
                                  go_build=[*args, relative, "./cmd/owlmail"], vcs_modified=False)
    require(not run(repo, "git", "status", "--porcelain"), "Build changed the source tree")
    return dict(details, commit=commit, version=version, tree=run(repo, "git", "rev-parse", "HEAD^{tree}"),
                binaries=binaries)


def build_pair(output):
    require(output.is_absolute(), "Output must be absolute")
    dest = output.parent.resolve(strict=True) / output.name
    require(dest != ROOT and ROOT not in dest.parents, "Output must be outside the checkout")
    require(not dest.exists() and not dest.is_symlink(), "Output already exists")
    with tempfile.TemporaryDirectory(prefix=".p02-", dir=dest.parent) as temp:
        stage = Path(temp)
        repo = stage / "src"
        repo.mkdir()
        checkout(repo)
        builds = {role: build(repo, stage, role) for role in ("gated", "candidate")}
        hashes = {item["sha256"] for row in builds.values() for item in row["binaries"].values()}
        require(len(hashes) == 2 * len(PLATFORMS), "Duplicate build output")
        manifest = dict(schema_version=1, kind="mock", scenario="SIM-Orchard", run_ref="SIM-01",
                        build_only=True, published=False, target_tested=False, release_approved=False,
                        source=SOURCE, toolchain=TOOLCHAIN, build_date_utc=STAMP,
                        go_mod_sha256=digest(repo / "go.mod"), go_sum_sha256=digest(repo / "go.sum"),
                        builds=builds)
        dest.mkdir(mode=0o700)
        for role in builds:
            (stage / role).rename(dest / role)
        (dest / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        build_pair(args.output)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")
