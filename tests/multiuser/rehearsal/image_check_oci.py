"""Preserve the exact Podman image config and uncompressed layers in a single-platform OCI layout."""
from hashlib import sha256
from io import BytesIO
import json
import re
import tarfile

import context19
import loopback
from native_probe import DIGEST, require, validate_image


PLATFORM = "linux/arm64"
TARGET = {"os": "linux", "architecture": "arm64"}
INDEX = "application/vnd.oci.image.index.v1+json"
MANIFEST = "application/vnd.oci.image.manifest.v1+json"
CONFIG = "application/vnd.oci.image.config.v1+json"
LAYER = "application/vnd.oci.image.layer.v1.tar"
VERSION = b'{"imageLayoutVersion":"1.0.0"}'


def _encode(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True).encode()


def _hash(data):
    return "sha256:" + sha256(data).hexdigest()


def _descriptor(media, data):
    return dict(digest=_hash(data), mediaType=media, size=len(data))


def _layer_program(raw):
    with tarfile.open(fileobj=BytesIO(raw), mode="r:") as layer:
        members = layer.getmembers()
        programs = [p for p in members if p.name == "app/owlmail" and p.isfile()]
        require(len(programs) == 1 and all(p == programs[0] or (p.name == "app" and p.isdir())
                                           for p in members), "Unexpected program layer")
        program = programs[0]
        require(program.mode & 0o111 and program.uid == program.gid == 1000, "Wrong program permissions")
        return sha256(layer.extractfile(program).read()).hexdigest()


def _platform(data, ident, digest):
    cfg = json.loads(data)
    require(cfg["os"] == "linux" and cfg["architecture"] == "arm64" and cfg["rootfs"]["type"] == "layers",
            "Unexpected platform")
    image = dict(Id=ident, Config=cfg["config"], Os=cfg["os"], Architecture=cfg["architecture"])
    validate_image(ident, digest, "arm64", PLATFORM, image, False)
    labels = cfg["config"]["Labels"]
    require(labels.get("org.opencontainers.image.version") == "0.16.0-p04-review"
            and labels.get("org.opencontainers.image.title") == "owlmail-local-review"
            and labels.get("io.owlmail.sim01.program") == digest, "Unexpected local image labels")
    return cfg["rootfs"]["diff_ids"]


def verify(folder, expected_index):
    """Only read content-addressed blobs. No tar member is extracted on disk."""
    raw = (folder / "index.json").read_bytes()
    require((folder / "oci-layout").read_bytes() == VERSION and _hash(raw) == expected_index,
            "OCI layout or index changed")

    def read(desc, media):
        require(re.fullmatch(DIGEST, desc["digest"]) and desc["mediaType"] == media, "Unexpected descriptor")
        path = folder / "blobs/sha256" / desc["digest"][7:]
        require(path.is_file() and not path.is_symlink(), "Invalid OCI blob")
        body = path.read_bytes()
        require(_hash(body) == desc["digest"] and type(desc["size"]) is int
                and desc["size"] == len(body), "OCI blob mismatch")
        return body

    index = json.loads(raw)
    require(index["schemaVersion"] == 2 and index["mediaType"] == INDEX and len(index["manifests"]) == 1,
            "Unexpected index")
    item = index["manifests"][0]
    require(item["platform"] == TARGET, "Unexpected index platform")
    manifest = json.loads(read(item, MANIFEST))
    require(manifest["mediaType"] == MANIFEST and manifest["schemaVersion"] == 2, "Unexpected manifest")
    config = read(manifest["config"], CONFIG)
    ident = _hash(config)
    digest = loopback.hashes(PLATFORM)["candidate"]
    ids = _platform(config, ident, digest)
    require(ids and ids == [r["digest"] for r in manifest["layers"]], "Layer order changed")
    for entry in manifest["layers"]:
        body = read(entry, LAYER)
    require(_layer_program(body) == digest, "Wrong packaged program")
    return dict(platform=PLATFORM, index_digest=_hash(raw), manifest_digest=item["digest"],
                config_digest=ident, layer_digests=ids, binary_sha256=digest,
                healthcheck_metadata=True, local_layout=True, registry_tested=False)


def freeze(archive, folder, config_id, layers):
    """Podman save --format oci-archive can discard Docker HEALTHCHECK. Retain the original bytes."""
    blobs = folder / "blobs/sha256"
    blobs.mkdir(parents=True)

    def write(media, raw):
        desc = _descriptor(media, raw)
        (blobs / desc["digest"][7:]).write_bytes(raw)
        return desc

    with tarfile.open(archive, mode="r:") as tar:
        def get(name):
            member = tar.getmember(name)
            require(member.isfile(), "Expected a file")
            return tar.extractfile(member).read()

        meta, = json.loads(get("manifest.json"))
        config = write(CONFIG, get(meta["Config"]))
        require(config["digest"] == config_id and json.loads(get(meta["Config"]))["rootfs"]["diff_ids"] == layers,
                "Exported configuration differs from Podman")
        descriptors = [write(LAYER, get(name)) for name in meta["Layers"]]
    require([r["digest"] for r in descriptors] == layers, "Exported layers differ from Podman")
    manifest = dict(schemaVersion=2, mediaType=MANIFEST, config=config, layers=descriptors)
    item = dict(write(MANIFEST, _encode(manifest)), platform=TARGET)
    raw = _encode(dict(schemaVersion=2, mediaType=INDEX, manifests=[item]))
    (folder / "oci-layout").write_bytes(VERSION)
    (folder / "index.json").write_bytes(raw)
    return verify(folder, _hash(raw))
