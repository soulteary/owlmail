"""Offline checks of the explicit-history candidate acceptance path."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lab import Failure
import verify


class ReviewTests(unittest.TestCase):
    def run_cases(self, explicit, touched=False):
        def setup(folder, **settings):
            self.assertEqual(settings["claim-policy"], "explicit-history" if explicit else "verified-email")
            (folder / "control").mkdir(parents=True)

        def rejection(_binary, root, label, _reason, **_options):
            if label == "unapproved policy" and touched:
                (root / "control/control.sqlite").touch()

        with tempfile.TemporaryDirectory() as tmp, patch.object(verify, "prepare", side_effect=setup), \
                patch.object(verify, "reject", side_effect=rejection) as reject, redirect_stdout(StringIO()):
            verify.refusals("candidate", "control", Path(tmp), explicit)
            return reject.call_args_list

    def test_review_adds_one_refusal_to_the_full_lab_set(self):
        lab, review = self.run_cases(False), self.run_cases(True)
        self.assertEqual((len(lab), len(review)), (25, 26))
        self.assertEqual([call.args[2:] for call in lab], [call.args[2:] for call in review[:1] + review[2:]])
        self.assertEqual(review[1].args[0], "candidate")
        self.assertEqual(review[1].kwargs, {"claim-policy": "verified-email"})
        self.assertIn("explicit-history", review[1].args[3])

    def test_refusal_must_not_touch_the_authority(self):
        with self.assertRaisesRegex(Failure, "unapproved policy initialized"):
            self.run_cases(True, touched=True)
