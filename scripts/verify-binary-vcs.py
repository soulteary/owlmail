#!/usr/bin/env python3
"""Reject unexpected source provenance and mislabeled release executables."""

from pathlib import Path
import subprocess
import sys


RELEASE_PLATFORMS = {
    "owlmail-linux-amd64": ("linux", "amd64"),
    "owlmail-linux-arm64": ("linux", "arm64"),
    "owlmail-darwin-amd64": ("darwin", "amd64"),
    "owlmail-darwin-arm64": ("darwin", "arm64"),
    "owlmail-windows-amd64.exe": ("windows", "amd64"),
}
MAIN = "github.com/soulteary/owlmail/cmd/owlmail"


def verify(binary, info, revision):
    expected = {"vcs": "git", "vcs.revision": revision, "vcs.modified": "false"}
    platform = RELEASE_PLATFORMS.get(Path(binary).name)
    if platform:
        expected.update(GOOS=platform[0], GOARCH=platform[1])
    paths = []
    settings = {}
    for line in info.splitlines():
        fields = line.split(None, 1)
        if len(fields) != 2:
            continue
        if fields[0] == "path":
            paths.append(fields[1])
        elif fields[0] == "build" and "=" in fields[1]:
            key, value = fields[1].split("=", 1)
            if key in expected and key in settings:
                raise ValueError(f"{binary}: duplicate {key}")
            settings[key] = value
    if platform and paths != [MAIN]:
        raise ValueError(f"{binary}: expected one main path {MAIN}, got {paths!r}")
    for key, value in expected.items():
        if settings.get(key) != value:
            raise ValueError(f"{binary}: expected {key}={value}, got {settings.get(key)!r}")


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: verify-binary-vcs.py BINARY [BINARY ...]")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    for binary in sys.argv[1:]:
        info = subprocess.check_output(["go", "version", "-m", binary], text=True)
        try:
            verify(binary, info, revision)
        except ValueError as error:
            raise SystemExit(str(error)) from error
        platform = RELEASE_PLATFORMS.get(Path(binary).name)
        suffix = f", {MAIN} for {'/'.join(platform)}" if platform else ""
        print(f"{binary}: clean VCS metadata at {revision}{suffix}")


if __name__ == "__main__":
    main()
