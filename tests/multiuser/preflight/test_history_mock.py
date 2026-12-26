"""Focused checks of persisted SIM-01 mailbox state, without changing routes."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from history_mock import History, NEW, ORIGINAL, OTHER


A, B = "SIM-A", "SIM-B"
OLD_A, OLD_B, OLD_NEW = "SIM-Past-A", "SIM-Past-B", "SIM-Past-A2"
PROOF = dict(subject=A, address=ORIGINAL, start=1, end=3, ref="SIM-Proof-A")


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def store(self, policy="verified-email", create=True):
        history = History(self.root, policy, create=create)
        self.addCleanup(history.close)
        return history

    def test_explicit_isolates_even_with_evidence(self):
        h = self.store("explicit-history")
        h.deliver(OLD_B, OTHER, None, 1)
        h.deliver(OLD_A, ORIGINAL, None, 1)
        self.assertEqual(h.unowned(), {"pending": [OLD_A, OLD_B], "isolated": []})
        self.assertEqual((h.visible(A), h.read(A, OLD_A), h.subjects()), ([], 404, set()))
        self.assertEqual(h.login(A, ORIGINAL, False, 2, PROOF), "verification_required")
        self.assertEqual((h.subjects(), h.visible(B), h.read(B, OLD_B)), ({A}, [], 404))
        self.assertEqual(h.login(A, ORIGINAL, True, 3, PROOF), "retained")
        h.deliver("SIM-Copy-A-01", ORIGINAL, A, 4)
        before = h.snapshot()
        h.close()
        h = self.store("explicit-history", create=False)
        self.assertEqual(h.unowned(), {"pending": [OLD_B], "isolated": [OLD_A]})
        self.assertEqual(h.login(A, ORIGINAL, True, 5), "none")
        self.assertEqual(h.visible(A), ["SIM-Copy-A-01"])
        self.assertEqual(h.read(A, OLD_A), 404)
        self.assertEqual(h.snapshot(), before)

    def test_merge_direct_and_second_merge_preserve_contents(self):
        h = self.store()
        h.deliver(OLD_A, ORIGINAL, None, 1)
        h.deliver(OLD_B, OTHER, None, 1)
        h.login(A, ORIGINAL, False, 2)
        h.close()
        h = self.store(create=False)
        self.assertEqual(h.subjects(), {A})
        self.assertEqual(h.login(A, ORIGINAL, True, 3, PROOF), "merged")
        other = dict(PROOF, subject=B, address=OTHER, ref="SIM-Proof-B")
        self.assertEqual(h.login(B, OTHER, True, 3, other), "direct")
        self.assertEqual(h.login(B, OTHER, True, 4), "none")
        previous = h.snapshot()
        h.deliver(OLD_NEW, NEW, None, 5)
        updated = dict(PROOF, address=NEW, ref="SIM-Proof-A2", start=5, end=6)
        self.assertEqual(h.login(A, NEW, True, 6, updated), "merged")
        h.close()
        h = self.store(create=False)
        self.assertEqual(h.unowned(), {"pending": [], "isolated": []})
        self.assertEqual((h.visible(A), h.visible(B)), ([OLD_A, OLD_NEW], [OLD_B]))
        self.assertEqual((h.read(B, OLD_A), h.read(A, OLD_B), h.read(A, OLD_NEW)), (404, 404, 200))
        self.assertEqual(h.snapshot(), {**previous, OLD_NEW: {
            "owner": A, "address": NEW, "sha256": sha256(b"Mock content for SIM-Past-A2").hexdigest()}})

    def test_full_pending_window_required_before_any_write(self):
        h = self.store()
        h.deliver(OLD_A, ORIGINAL, None, 1)
        h.deliver("SIM-Copy-A-01", ORIGINAL, None, 2)
        before = h.snapshot()
        for bad in (None, True, {}, dict(PROOF, start=2), dict(PROOF, end=2), dict(PROOF, subject=B),
                    dict(PROOF, address=NEW), dict(PROOF, ref="SIM-Proof-A2"), dict(PROOF, start=True)):
            with self.subTest(proof=bad), self.assertRaisesRegex(ValueError, "continuous"):
                h.login(A, ORIGINAL, True, 3, bad)
        self.assertEqual((h.snapshot(), h.subjects()), (before, set()))
        h.login(A, ORIGINAL, False, 2)
        with self.assertRaises(ValueError):
            h.login(A, ORIGINAL, True, 3)
        self.assertEqual(h.visible(A), [])
        self.assertEqual(h.login(A, ORIGINAL, True, 3, PROOF), "merged")
        self.assertEqual(h.visible(A), ["SIM-Copy-A-01", OLD_A])

    def test_storage_and_fixture_guards(self):
        with self.assertRaises(ValueError):
            self.store(create=False)
        h = self.store()
        h.deliver(OLD_A, ORIGINAL, None, 1)
        for args in ((OLD_A, ORIGINAL, None), (OLD_B, ORIGINAL, None), (OLD_B, OTHER, B)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                h.deliver(*args, 2)
        with h.db:
            h.db.execute("UPDATE mail SET body=?", (b"changed",))
        h.close()
        with self.assertRaises(ValueError):
            self.store("explicit-history", create=False)
        with self.assertRaisesRegex(ValueError, "body changed"):
            self.store(create=False).snapshot()


if __name__ == "__main__":
    unittest.main()
