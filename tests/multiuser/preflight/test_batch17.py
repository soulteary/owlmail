"""SIM-01 checks use only disposable files. No binary, compiler or deployment required."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import batch17
import check
import inventory_mock
import release_review


class Batch17(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.read(check.HERE / "mock.json")
        cls.reference = check.read(check.HERE / "p02.v0.16.0.json")
        cls.inventory = inventory_mock.run()
        cls.review = release_review.run()

    def join(self, inventory, review):
        with patch.object(inventory_mock, "run", return_value=inventory), \
                patch.object(release_review, "run", return_value=review):
            return batch17.run()

    def test_preparation_is_not_approval(self):
        result = self.join(self.inventory, self.review)
        self.assertFalse(result["target_tested"] or result["pilot_approved"] or result["published"])
        tasks = result["tasks"]
        self.assertEqual(set(tasks), {"P01", "P02", "T02.0", "T16.0", "T17.0"})
        self.assertEqual(tasks["P02"]["status"], "not_supplied")
        self.assertEqual(tasks["P01"]["target"], dict.fromkeys(("T02", "T16", "T17"), "not_signed"))
        storage = tasks["T17.0"]
        self.assertFalse(storage["physical_storage_verified"] or storage["timing_measured"])
        self.assertFalse(storage["text_fixtures"]["executable"])
        self.assertEqual(storage["plan"], self.data["T17.0"])
        self.assertEqual(storage["rehearsal"]["timing"]["base_only_gap_seconds"], 60)
        self.assertFalse(storage["rehearsal"]["delta_imported"])

    def test_joint_scope(self):
        for field, value in (("config_ref", "Other"), ("live_delivery", True), ("pilot_approved", True),
                             ("public_gate", "open"), ("target_tested", True), ("run_ref", "SIM-02")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.join(dict(self.inventory, **{field: value}), self.review)
        for task, key, value in (("T17.3", "config_ref", "Changed"), ("T17.5", "human_signatures", ["A"]),
                                 ("T17.5", "decision", "approved")):
            changed = deepcopy(self.review)
            changed["tasks"][task][key] = value
            with self.assertRaises(ValueError):
                self.join(self.inventory, changed)
        changed = deepcopy(self.review)
        changed["tasks"]["T17.3"]["rollback"]["root_ref"] = "SIM-Restore"
        with self.assertRaises(ValueError):
            self.join(self.inventory, changed)

    def test_p02_files_do_not_qualify_as_target_artifacts(self):
        programs = {item["sha256"] for row in self.reference["builds"].values() for item in row["binaries"].values()}
        self.assertEqual(programs, check.P02_HASHES)
        self.assertEqual(len(programs), 4)
        for value in programs:
            for field in ("candidate_sha256", "gated_sha256", "candidate_manifest_sha256", "gated_manifest_sha256"):
                self.assertFalse(check.valid(field, value, mock=False))

    def test_pair_scope_and_build_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            for path, replacement in ((["kind"], "target"), (["run_ref"], "Other"), (["published"], True),
                                      (["source", "commit"], "old"), (["target_tested"], True),
                                      (["builds", "candidate", "binaries", "linux/arm64", "go_build"], ["go"]),
                                      (["builds", "gated", "binaries", "darwin/arm64", "file"], "elsewhere")):
                pair = deepcopy(self.reference)
                row = pair
                for field in path[:-1]:
                    row = row[field]
                row[path[-1]] = replacement
                (Path(tmp) / "manifest.json").write_text(json.dumps(pair))
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Mixed P02"):
                    batch17.verify_pair(Path(tmp), self.data)

    def test_manifest_alone_and_substitute_program_fail(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(batch17, "_read_build") as inspect:
            root = Path(tmp)
            (root / "manifest.json").write_text(json.dumps(self.reference, indent=4))
            with self.assertRaisesRegex(ValueError, "Mismatched P02 file"):
                batch17.verify_pair(root, self.data)
            program = root / "candidate" / "owlmail-darwin-arm64"
            program.parent.mkdir()
            program.write_bytes(b"SIM-candidate")
            with self.assertRaisesRegex(ValueError, "Mismatched P02 file"):
                batch17.verify_pair(root, self.data)
            inspect.assert_not_called()

    def test_read_only_go_metadata(self):
        values = {"GOOS": "linux", "GOARCH": "arm64", "CGO_ENABLED": "0", "vcs.revision": "abc",
                  "vcs.modified": "false", "-buildmode": "exe", "-trimpath": "true"}
        def verify(opts):
            info = dict(Path="github.com/soulteary/owlmail/cmd/owlmail", GoVersion="go1.27.5",
                        Settings=[dict(Key=k, Value=v) for k, v in opts.items()])
            with patch.object(batch17.subprocess, "run",
                              return_value=SimpleNamespace(returncode=0, stdout=json.dumps(info))) as run:
                batch17._read_build(Path("never-executed"), "linux/arm64", "abc", "go1.27.5")
                self.assertEqual(run.call_args.args[0][:4], ["go", "version", "-m", "-json"])
        verify(values)
        for key in (*values, "-tags"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify(dict(values, **{key: "different"}))

    def test_no_target_option(self):
        with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(batch17.main(["--target", "private-path"]), 2)
        self.assertFalse(out.getvalue())
        self.assertNotIn("private-path", err.getvalue())
