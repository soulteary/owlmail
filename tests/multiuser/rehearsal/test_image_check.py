"""T17.2 synthetic image and engine-state checks. No Podman or service needed."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import context19
import image_check as lab
import image_check_oci as oci


def archive(entries):
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as writer:
        for name, content in entries:
            item = tarfile.TarInfo(name)
            item.uid = item.gid = 1000
            item.mode = 0o755
            item.size = len(content)
            writer.addfile(item, BytesIO(content))
    return stream.getvalue()


class ImageEvidence(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.layout = self.root / "oci"
        self.program = b"synthetic test bytes"
        self.binary = oci._hash(self.program)[7:]
        self.layer = archive([("app/owlmail", self.program)])
        self.settings = dict(User="owlmail", Volumes=None, Entrypoint=["/app/owlmail"],
                             Healthcheck=dict(Test=["CMD-SHELL", lab.COMMAND], Interval=30000000000,
                                              Timeout=3000000000, StartPeriod=5000000000, Retries=3),
                             Labels={"org.opencontainers.image.version": "0.16.0-p04-review",
                                     "org.opencontainers.image.title": "owlmail-local-review",
                                     "io.owlmail.sim01.program": self.binary})
        pins = patch.object(oci.loopback, "hashes", return_value={"candidate": self.binary})
        pins.start()
        self.addCleanup(pins.stop)

    def freeze(self):
        rootfs = dict(type="layers", diff_ids=[oci._hash(self.layer)])
        config = oci._encode(dict(os="linux", architecture="arm64", config=self.settings, rootfs=rootfs))
        manifest = [dict(Config="config.json", Layers=["layer.tar"])]
        path = self.root / "image.tar"
        path.write_bytes(archive([("manifest.json", oci._encode(manifest)), ("layer.tar", self.layer),
                                  ("config.json", config)]))
        return oci.freeze(path, self.layout, oci._hash(config), rootfs["diff_ids"])

    def test_exact_config_layer_and_executable(self):
        result = self.freeze()
        self.assertEqual(result, oci.verify(self.layout, result["index_digest"]))
        self.assertEqual(result["binary_sha256"], self.binary)
        self.assertEqual(result["platform"], "linux/arm64")
        self.assertFalse(result["registry_tested"])

    def test_no_unbound_input_digest_or_changed_blob(self):
        result = self.freeze()
        with self.assertRaises(ValueError):
            oci.verify(self.layout, oci._hash(b"wrong index"))
        for key in [result["config_digest"], result["manifest_digest"], *result["layer_digests"]]:
            path = self.layout / "blobs/sha256" / key[7:]
            before = path.read_bytes()
            path.write_bytes(before + b" ")
            with self.assertRaises(ValueError):
                oci.verify(self.layout, result["index_digest"])
            path.write_bytes(before)

    def test_index_platform_is_part_of_scope(self):
        self.freeze()
        path = self.layout / "index.json"
        index = json.loads(path.read_bytes())
        index["manifests"][0]["platform"]["architecture"] = "amd64"
        path.write_bytes(oci._encode(index))
        with self.assertRaises(ValueError):
            oci.verify(self.layout, oci._hash(path.read_bytes()))

    def test_lost_default_probe_rejected(self):
        del self.settings["Healthcheck"]
        with self.assertRaises(ValueError):
            self.freeze()

    def test_repacked_program_cannot_override_pin(self):
        self.layer = archive([("app/owlmail", b"another executable")])
        with self.assertRaises(ValueError):
            self.freeze()

    def test_added_file_in_program_layer_rejected(self):
        self.layer = archive([("app/owlmail", self.program), ("app/other", b"extra")])
        with self.assertRaises(ValueError):
            self.freeze()

    def test_fresh_automatic_probe_required(self):
        success = dict(Running=True, Health=dict(Status="healthy", Log=[dict(Start="first", ExitCode=0)]))
        self.assertEqual(lab.scheduled(success, None), "first")
        self.assertIsNone(lab.scheduled(success, "first"))
        altered = deepcopy(success)
        altered["Health"]["Log"][0]["ExitCode"] = 1
        self.assertIsNone(lab.scheduled(altered, None))
        for state in (dict(success, Running=False), dict(Running=True), dict(success, Health={"Status": "unhealthy"})):
            with self.assertRaises(ValueError):
                lab.scheduled(state, None)

    def test_private_volume_and_engine_network(self):
        volume = dict(Type="volume", Name="mock", Destination="/state", RW=True)
        config = dict(ReadonlyRootfs=True, NetworkMode="none")
        info = dict(Image="image", Mounts=[volume], HostConfig=config)
        lab.check_container(info, "image", "mock")
        for case in (dict(info, Image="other"), dict(info, Mounts=[]), dict(info, Mounts=[volume, volume]),
                     dict(info, HostConfig=dict(config, NetworkMode="bridge")),
                     dict(info, HostConfig=dict(config, ReadonlyRootfs=False))):
            with self.assertRaises(ValueError):
                lab.check_container(case, "image", "mock")
