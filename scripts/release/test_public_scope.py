from pathlib import Path
import unittest

from public_scope import distributable


class DistributionScope(unittest.TestCase):
    def test_only_public_schema(self):
        public = {"x-owlmail-mode": "multiuser", "x-owlmail-public-startup-gated": True}
        self.assertTrue(distributable(public))
        for change in [{"x-owlmail-review-only": flag} for flag in (True, False, None)] + [
                {"x-owlmail-review-claim-policy": "explicit-history"},
                {"x-owlmail-public-startup-gated": 1}, {"x-owlmail-public-startup-gated": False}]:
            self.assertFalse(distributable({**public, **change}))
        self.assertFalse(distributable({}))

    def test_checks_precede_distribution(self):
        repo = Path(__file__).resolve().parents[2]
        for path, step in [
            (".github/workflows/build.yml", "Upload main branch snapshots"),
            (".github/workflows/docker.yml", "Log in to Container Registry"),
            (".github/workflows/release.yml", "Log in to Container Registry"),
            ("scripts/release/p03/release.yml", "Require restricted staging storage"),
        ]:
            with self.subTest(workflow=path):
                workflow = (repo / path).read_text()
                self.assertLess(workflow.index("python3 -B scripts/release/public_scope.py"),
                                workflow.index("name: " + step))
