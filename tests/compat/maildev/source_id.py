"""Content ID for pairing a local OwlMail executable and its build inputs."""
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def source_id(root=ROOT):
    inputs = [root / name for name in ("go.mod", "go.sum", "VERSION")]
    for directory in ("cmd/owlmail", "internal", "web"):
        inputs.extend(p for p in (root / directory).rglob("*.go") if not p.name.endswith("_test.go"))
    inputs.extend(p for p in (root / "openapi").glob("*.go") if not p.name.endswith("_test.go"))
    # Match the embedded OpenAPI documents and web/assets.go. Exclude the observations, docs and tests so that
    # checking in fresh results cannot change the identity of the program.
    inputs.extend(root / "openapi" / name for name in ("openapi.json", "openapi.yaml", "multiuser.json", "multiuser.yaml"))
    inputs.extend(p for p in (root / "web").iterdir() if p.suffix in (".css", ".html", ".js", ".svg"))
    digest = sha256()
    for path in sorted(inputs, key=lambda p: p.relative_to(root).as_posix()):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return "src-sha256-" + digest.hexdigest()


if __name__ == "__main__":
    print(source_id())
