"""T17.2 standalone fixture checks. No executable, listener, SDK or package is needed."""
from contextlib import redirect_stderr, redirect_stdout
from email.parser import BytesParser
from email.policy import default
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import context19
import lab
import standalone_check as standalone


class StandaloneTests(unittest.TestCase):
    def test_old_settings_are_relative_and_have_no_identity_settings(self):
        base = {"ip": lab.HOST, "web-ip": lab.HOST, "smtp": 0, "web": 0, "mail-directory": "mail"}
        self.assertEqual(json.loads(standalone._config(False)), base)
        self.assertEqual(json.loads(standalone._config(True)), {**base, "mail-index-path": "index.sqlite"})

    def test_calendar_bytes_and_known_recipient(self):
        sample = standalone._wire("SIM-Read")
        message = BytesParser(policy=default).parsebytes(sample)
        self.assertEqual(message["To"], standalone.RECIPIENT)
        self.assertTrue(message["Date"])
        self.assertEqual(message.get_body().get_content().strip(), "SIM-01 SIM-Read")
        file, = message.iter_attachments()
        self.assertEqual(file.get_payload(decode=True), standalone.ICS)
        self.assertEqual(sample, standalone._wire("SIM-Read"))

    def test_copies_are_independent_and_destination_is_fresh(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            message = source / "item"
            message.write_bytes(b"original")
            first = standalone._tree(source)
            standalone._copy(source, root / "recovery", first)
            message.write_bytes(b"later")
            self.assertEqual(standalone._tree(root / "recovery"), first)
            with self.assertRaises(lab.Failure):
                standalone._copy(source, root / "again", first)
            with self.assertRaises(lab.Failure):
                standalone._copy(source, root / "recovery", standalone._tree(source))

    def test_reject_symlink_in_stopped_store(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "link").symlink_to(root / "missing")
            with self.assertRaises(lab.Failure):
                standalone._tree(root)

    def test_stale_read_flag_or_duplicate_sequence_is_rejected(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            meta = root / "mail/.owlmail-meta"
            meta.mkdir(parents=True)
            for key in ("one", "two"):
                (meta / (key + ".json")).write_text(json.dumps(dict(read=False, sequence="SIM-1")))
            items = {key: (key, None, None, False, None) for key in ("one", "two")}
            with self.assertRaises(lab.Failure):
                standalone._sequences(root, items)
            with self.assertRaises(lab.Failure):
                standalone._sequences(root, {"one": ("one", None, None, True, None)})

    def test_websocket_accepts_short_and_extended_text_but_rejects_wrong_frame(self):
        for body in (b'{"type":"new"}', b'{"type":"new"}' + b" " * 140):
            size = bytes([len(body)]) if len(body) < 126 else b"\x7e" + len(body).to_bytes(2, "big")
            self.assertEqual(standalone._frame(BytesIO(b"\x81" + size + body)), {"type": "new"})
        for raw in (b"", b"\x82\x02{}", b"\x81\x82{}", b"\x81\x7f" + (65537).to_bytes(8, "big")):
            with self.subTest(raw=raw), self.assertRaises(lab.Failure):
                standalone._frame(BytesIO(raw))

    def test_incomplete_or_skipped_mcp_cannot_pass(self):
        for log in ("", "--- PASS: TestReadOnlyAgent (0s)", "--- SKIP: TestControlledAgent (0s)"):
            with self.assertRaises(lab.Failure):
                standalone._mcp_result(log)

    def test_mismatched_pair_fails_before_subprocess(self):
        with TemporaryDirectory() as temp, patch.object(standalone.os, "geteuid", return_value=1000), \
             patch("subprocess.Popen") as launch:
            path = Path(temp) / "private-name"
            path.write_text("other")
            with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                self.assertEqual(standalone.main(["--release", str(path), "--candidate", str(path)]), 1)
            launch.assert_not_called()
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn(path.name, err.getvalue())
