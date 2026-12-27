"""Offline regression tests. No git tag, compiler, credentials or service needed."""
from functools import partial
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import build_pair as pair


class PairTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.checkout = self.root / "checkout"
        self.checkout.mkdir()
        self.dest = self.root / "review"
        pinned = patch.object(pair, "ROOT", self.checkout)
        pinned.start()
        self.addCleanup(pinned.stop)

    def test_private_output(self):
        self.dest.mkdir()
        symlink = self.root / "link"
        symlink.symlink_to(self.checkout, target_is_directory=True)
        with patch.object(pair, "checkout") as checkout:
            for target in (self.dest, Path("relative"), self.checkout / "dist", symlink / "dist"):
                with self.subTest(target=target), self.assertRaises(ValueError):
                    pair.build_pair(target)
            checkout.assert_not_called()

    def test_clean_environment(self):
        injected = dict(GOFLAGS="-tags=multiuser_u1", GIT_DIR="/outside", GIT_CONFIG_COUNT="1",
                        OWLMAIL_MODE="multiuser", GH_TOKEN="unused")
        with patch.dict(os.environ, injected):
            env = pair.environment()
        self.assertFalse(injected.keys() & env.keys())
        self.assertEqual(env["GIT_ALLOW_PROTOCOL"], "file")
        self.assertEqual(env["GOPROXY"], "off")
        self.assertEqual(env["GOTOOLCHAIN"], "local")

    def test_pinned_source(self):
        refs = [pair.SOURCE[k] for k in ("tag_object", "commit", "tree")]
        for index in range(len(refs)):
            with self.subTest(index=index), patch.object(pair, "run", side_effect=["", "", *refs[:index], "other"]):
                with self.assertRaisesRegex(ValueError, "Unexpected local"):
                    pair.checkout(self.root)

    def test_no_modification_on_drift(self):
        with self.assertRaisesRegex(ValueError, "private scratch"):
            pair.prepare_candidate(self.checkout)
        repo = self.root / ".p02-mock/src"
        mode = repo / pair.MODE
        mode.parent.mkdir(parents=True)
        mode.write_bytes(b"different input")
        with self.assertRaisesRegex(ValueError, "gate source"):
            pair.prepare_candidate(repo)
        self.assertEqual(mode.read_bytes(), b"different input")

    def test_binary_metadata(self):
        info = ("owlmail: go1.27.5\n\tpath\tgithub.com/soulteary/owlmail/cmd/owlmail\n"
                "\tbuild\tGOARCH=arm64\n\tbuild\tGOOS=linux\n\tbuild\tCGO_ENABLED=0\n"
                "\tbuild\tvcs=git\n\tbuild\tvcs.revision=revisionA\n"
                "\tbuild\tvcs.modified=false\n\tbuild\t-trimpath=true\n")
        pair.verify_metadata(info, "linux/arm64", "revisionA")
        for field in ("arm64", "linux", "CGO_ENABLED", "revisionA", "false", "1.27.5", "cmd/owlmail", "trimpath"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                pair.verify_metadata(info.replace(field, "other"), "linux/arm64", "revisionA")
        with self.assertRaises(ValueError):
            pair.verify_metadata(info + "\tbuild\t-tags=fixture", "linux/arm64", "revisionA")

    @staticmethod
    def simulate(repo, stage, role, *, duplicate=False):
        (repo / "go.mod").write_bytes(b"module")
        (repo / "go.sum").write_bytes(b"sum")
        (stage / role).mkdir()
        binaries = {}
        for platform in pair.PLATFORMS:
            data = (platform if duplicate else role + platform).encode()
            path = stage / role / platform.split("/")[0]
            path.write_bytes(data)
            binaries[platform] = dict(sha256=pair.digest(path))
        return dict(binaries=binaries)

    def test_failure_leaves_no_pair(self):
        duplicate = partial(self.simulate, duplicate=True)
        with patch.object(pair, "checkout"), patch.object(pair, "build", side_effect=duplicate):
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                pair.build_pair(self.dest)
        self.assertEqual(list(self.root.iterdir()), [self.checkout])

    def test_output_never_approves(self):
        with patch.object(pair, "checkout"), patch.object(pair, "build", side_effect=self.simulate):
            pair.build_pair(self.dest)
        self.assertEqual(self.dest.stat().st_mode & 0o077, 0)
        manifest = json.loads((self.dest / "manifest.json").read_bytes())
        self.assertEqual(manifest["kind"], "mock")
        self.assertEqual(manifest["run_ref"], "SIM-01")
        self.assertTrue(manifest["build_only"])
        self.assertFalse(manifest["published"] or manifest["target_tested"] or manifest["release_approved"])
        self.assertEqual(set(manifest["builds"]), {"gated", "candidate"})
