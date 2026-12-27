#!/usr/bin/env python3
"""Freeze one OwlMail release and verify the exact bytes before promotion."""

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

BINARIES = ("owlmail-linux-amd64", "owlmail-linux-arm64", "owlmail-darwin-amd64",
            "owlmail-darwin-arm64", "owlmail-windows-amd64.exe")
ASSETS = BINARIES + tuple(name + ".spdx.json" for name in BINARIES) + ("owlmail-licenses.tar.gz",)
FILES = ASSETS + ("checksums.txt", "image.tar")
ARCHIVE = FILES + ("manifest.json",)
PLATFORMS = {"linux/amd64", "linux/arm64"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checksum(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def source(tag):
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    version = Path("VERSION").read_text().strip()
    require(tag == "v" + version and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", tag),
            "tag and VERSION differ")
    commit = git("rev-parse", "HEAD")
    require(commit == git("rev-parse", f"refs/tags/{tag}^{{commit}}"), "tag moved")
    require(not git("status", "--porcelain", "--untracked-files=no"), "tracked source changed")
    epoch = int(git("show", "-s", "--format=%ct", commit))
    return {
        "version": version, "tag": tag, "tag_object": git("rev-parse", f"refs/tags/{tag}"),
        "commit": commit, "tree": git("rev-parse", "HEAD^{tree}"),
        "build_date": datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inputs": {p: checksum(Path(p)) for p in ("go.mod", "go.sum", ".bun-version", "Dockerfile",
                                                  ".github/workflows/release.yml")},
    }


def members(archive):
    entries = {}
    for item in archive:
        if item.isdir():
            continue
        require(item.isfile() and item.name not in entries, "unexpected link or duplicate entry")
        entries[item.name] = item
    return entries


def binary_in_layer(data):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as layer:
        binary = None
        for member in layer:
            name = member.name.removeprefix("./")
            require(name not in (".wh.app", ".wh..wh..opq", "app/.wh.owlmail", "app/.wh..wh..opq"),
                    "masked image executable")
            if name == "app/owlmail":
                require(member.isfile() and member.mode & 0o111 and binary is None, "invalid image executable")
                binary = digest(layer.extractfile(member).read())
        return binary


def image_manifest(path, metadata):
    """Check the complete Buildx OCI graph, including the per-platform attestations."""
    with tarfile.open(path, "r:") as image:
        entries = members(image)

        def read(name):
            return image.extractfile(entries[name]).read()

        def blob(desc):
            name = desc["digest"]
            require(re.fullmatch("sha256:[a-f0-9]{64}", name), "invalid OCI descriptor")
            data = read("blobs/sha256/" + name[7:])
            require(name == "sha256:" + digest(data) and len(data) == desc["size"], "OCI blob drift")
            return data

        require(json.loads(read("oci-layout"))["imageLayoutVersion"] == "1.0.0", "expected OCI layout")
        roots = json.loads(read("index.json"))["manifests"]
        require(len(roots) == 1, "expected one multi-architecture OCI index")
        index = json.loads(blob(roots[0]))
        platforms, attestations = {}, {}
        for desc in index["manifests"]:
            manifest = json.loads(blob(desc))
            config = json.loads(blob(manifest["config"]))
            annotations = desc.get("annotations", {})
            if annotations.get("vnd.docker.reference.type") == "attestation-manifest":
                target = annotations["vnd.docker.reference.digest"]
                require(target not in attestations, "duplicate attestation manifest")
                types = set()
                for layer in manifest["layers"]:
                    statement = json.loads(blob(layer))
                    require(any(s["digest"].get("sha256") == target[7:] for s in statement["subject"]),
                            "attestation subject differs")
                    types.add(statement["predicateType"])
                require("https://spdx.dev/Document" in types and
                        any(t.startswith("https://slsa.dev/provenance/") for t in types),
                        "missing image SBOM or provenance")
                attestations[target] = desc["digest"]
                continue
            platform = desc["platform"]["os"] + "/" + desc["platform"]["architecture"]
            require(platform in PLATFORMS and platform not in platforms, "unexpected or duplicate platform")
            require(config["os"] + "/" + config["architecture"] == platform, "image architecture differs")
            labels = config["config"]["Labels"]
            for name, field in (("revision", "commit"), ("version", "version")):
                require(labels["org.opencontainers.image." + name] == metadata[field], "OCI label differs")
            binaries = [binary_in_layer(blob(layer)) for layer in manifest["layers"]]
            found = [item for item in binaries if item]
            # Dockerfile chown may copy the same executable into a later layer.
            require(len(set(found)) == 1, "missing or conflicting /app/owlmail")
            platforms[platform] = {"manifest": desc["digest"], "binary_sha256": found[0]}
        require(set(platforms) == PLATFORMS, "incomplete platform set")
        require(set(attestations) == {item["manifest"] for item in platforms.values()},
                "missing or unrelated image attestation")
        return {"index": roots[0]["digest"], "platforms": platforms, "attestations": attestations}


def manifest(root, metadata):
    files = {}
    for name in FILES:
        path = root / name
        require(not path.is_symlink() and path.is_file() and path.stat().st_size, "missing asset: " + name)
        files[name] = {"bytes": path.stat().st_size, "sha256": checksum(path)}
    expected = sorted(files[name]["sha256"] + "  " + name for name in ASSETS)
    require(sorted((root / "checksums.txt").read_text().splitlines()) == expected, "checksum list differs")
    for name in BINARIES:
        require(json.loads((root / (name + ".spdx.json")).read_bytes())["spdxVersion"].startswith("SPDX-"),
                "invalid SPDX document")
    data = {"schema": 1, "source": metadata, "files": files, "image": image_manifest(root / "image.tar", metadata)}
    return (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()


def stage(root, archive, metadata):
    record = manifest(root, metadata)
    with tarfile.open(archive, "x:") as out:
        for name in ARCHIVE:
            item = tarfile.TarInfo(name)
            item.mode = 0o755 if name in BINARIES else 0o644
            if name == "manifest.json":
                item.size = len(record)
                out.addfile(item, io.BytesIO(record))
            else:
                path = root / name
                item.size = path.stat().st_size
                with path.open("rb") as src:
                    out.addfile(item, src)
    return checksum(archive)


def verify(archive, expected, output, metadata):
    require(re.fullmatch("[a-f0-9]{64}", expected) and checksum(archive) == expected,
            "staged bytes differ from independently supplied SHA-256")
    require(not output.exists() and not output.is_symlink(), "output directory must be new")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp) / "verified"
        root.mkdir(mode=0o700)
        with tarfile.open(archive, "r:") as bundle:
            entries = members(bundle)
            require(set(entries) == set(ARCHIVE), "unexpected set of staged files")
            for name in ARCHIVE:
                with (root / name).open("xb") as dst:
                    shutil.copyfileobj(bundle.extractfile(entries[name]), dst)
                if name in BINARIES:
                    (root / name).chmod(0o755)
        require((root / "manifest.json").read_bytes() == manifest(root, metadata),
                "source, image or executable drift requires fresh acceptance")
        root.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    freeze = commands.add_parser("stage")
    freeze.add_argument("--root", type=Path, default=Path("."))
    check = commands.add_parser("verify")
    check.add_argument("--output", type=Path, required=True)
    check.add_argument("--sha256", required=True)
    for cmd in (freeze, check):
        cmd.add_argument("--tag", required=True)
        cmd.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    metadata = source(args.tag)
    if args.action == "stage":
        print(stage(args.root, args.archive, metadata))
    else:
        verify(args.archive, args.sha256, args.output, metadata)
        print("Verified staged bytes. Deployment and distribution require separate decisions.")


if __name__ == "__main__":
    main()
