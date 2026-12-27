"""Offline tests of the SIM-01 runner. No executables or listeners are needed."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import verify_history as history


class HistoryTests(unittest.TestCase):
    def test_cli_rejects_arguments_and_redacts_failures(self):
        for args, code in (([], 2), (["--url", "private"], 2), (["--pair", "private"], 1)):
            with patch.object(history, "run", side_effect=ValueError("private")) as run, \
                    redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                self.assertEqual(history.main(args), code)
                self.assertEqual(out.getvalue(), "")
                self.assertNotIn("private", err.getvalue())
                if code == 2:
                    run.assert_not_called()

    def test_requires_native_mac(self):
        with patch.object(history.platform, "machine", return_value="x86_64"), \
                patch.object(history, "inputs") as inputs, self.assertRaises(history.lab.Failure):
            history.run(Path("."))
        inputs.assert_not_called()

    def test_requires_known_pair_and_keeps_import_path(self):
        original = list(sys.path)
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            history.inputs(Path(tmp))
        self.assertEqual(sys.path, original)

    def test_offline_edit_refuses_active_listener(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(history.subprocess, "run") as run:
            root = Path(tmp)
            (root / "listeners.json").touch()
            with self.assertRaises(history.lab.Failure):
                history.edit("unreachable", root, "a", "block")
            run.assert_not_called()

    def test_copy_integrity_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            pair = dict(builds={}, manifest_sha256="manifest")
            ref = dict(environment_ref="SIM-Orchard", run_ref="SIM-01", inventory_sha256="mock",
                       ownership={"copies": {}})
            for role in ("candidate", "gated"):
                path = folder / role / "owlmail-darwin-arm64"
                path.parent.mkdir()
                path.write_text(role)
                pair["builds"][role] = {"sha256": {"darwin/arm64": history.digest(path)}}
            with patch.object(history.sys, "platform", "darwin"), \
                    patch.object(history.platform, "machine", return_value="arm64"), \
                    patch.object(history, "inputs", return_value=(pair, ref)), \
                    patch.object(history, "exercise", return_value={}) as exercise:
                report = history.run(folder)
                self.assertTrue(report["passed"])
                self.assertFalse(report["target_tested"] or report["release_approved"])
                self.assertEqual(report["public_gate"], "keep_closed")
                scratch = exercise.call_args.args[0].parent
                self.assertNotEqual(scratch, folder)
                self.assertFalse(scratch.exists())
                exercise.side_effect = history.lab.Failure("stopped")
                with self.assertRaises(history.lab.Failure):
                    history.run(folder)
                self.assertFalse(exercise.call_args.args[0].parent.exists())
                exercise.reset_mock()
                path.write_text("changed")
                with self.assertRaisesRegex(history.lab.Failure, "Executable drift"):
                    history.run(folder)
                exercise.assert_not_called()
