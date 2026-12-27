"""The recovery handoff and queue fences need no running service."""
from contextlib import closing, redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import context19
import cold_checkpoint as cold
import delivery
import evidence
import lab
import run
from signoff import _digest


class ColdCheckpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.stages = run.run()["offline"]

    def test_offline_envelope(self):
        row = self.stages["T17.3"]
        self.assertEqual(row["record_sha256"], _digest({k: v for k, v in row.items() if k != "record_sha256"}))
        self.assertEqual(row["sources"], {k: _digest(self.stages[k]) for k in cold.TASKS})
        self.assertEqual(row["freeze_sha256"], self.stages["T17.2"]["record_sha256"])
        self.assertIsNone(row["lab"])
        self.assertEqual(row["model"]["missing"], dict(base_only=1, after_preservation=0, user_visible=1))
        self.assertEqual(row["public_gate"], "keep_closed")
        self.assertEqual(row["human_signatures"], [])
        for k in ("published", "target_tested", "pilot_approved", "release_approved", "service_resumed"):
            self.assertIs(row[k], False)
        with self.assertRaises(ValueError):
            evidence.target_inventory(row)

    def test_stale_inputs_rejected(self):
        for stage in cold.TASKS:
            with self.subTest(stage=stage), self.assertRaises(lab.Failure):
                cold.offline(self.data, dict(self.stages, **{stage: dict(self.stages[stage], target_tested=True)}))

    def test_changed_recovery_model_never_starts(self):
        edited = deepcopy(self.stages)
        edited["T17.3"]["model"]["missing"]["user_visible"] = 0
        with patch.object(cold.loopback, "programs") as start, self.assertRaises(lab.Failure):
            cold.live(None, None, self.data, {}, edited, {}, {}, {})
        start.assert_not_called()

    def test_changed_live_freeze_never_starts(self):
        joint = {"T17.2": dict(self.stages["T17.2"], published=True)}
        with patch.object(cold.freeze, "_program", return_value={}), \
                patch.object(cold.freeze, "checked_record", return_value=self.stages["T17.2"]), \
                patch.object(cold.loopback, "programs") as start, self.assertRaises(lab.Failure):
            cold.live(None, None, self.data, {}, self.stages, joint, {}, {})
        start.assert_not_called()

    def test_fences_survive_reopen_and_attempts_do_not_change(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            before = delivery._run(self.data, root, None)
            row = cold._pause(root, before)
            self.assertEqual(row["blocked_writes"], ["producer", "relay", "enqueue", "claim", "submission"])
            self.assertEqual([row[k] for k in ("in_flight", "accepted_pending", "unknown", "unfinished",
                                               "unrelayed", "accepted", "attempts")], [0, 0, 0, 0, 0, 1, 1])
            with closing(sqlite3.connect(root / delivery.DB)) as db:
                for name, (_, probe) in cold.FENCES.items():
                    with self.subTest(name=name), self.assertRaisesRegex(sqlite3.IntegrityError, "paused"):
                        db.execute(probe)
                db.commit()
            self.assertEqual(delivery.inspect(root), before)

    def test_unsettled_queue_refuses_checkpoint(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            delivery._run(self.data, root, None)
            with closing(sqlite3.connect(root / delivery.DB)) as db:
                for mutation in ("task SET finished=0", "outbox SET relayed=0", "ledger SET pending=1",
                                 "ledger SET state='submitting'", "ledger SET state='unknown'",
                                 "attempt SET outcome='unknown'"):
                    db.execute("UPDATE " + mutation)
                    with self.subTest(mutation=mutation), self.assertRaises(lab.Failure):
                        cold._inventory(db)
                    db.rollback()

    def test_limits_and_actual_headroom(self):
        owners = {i: v for i, v in enumerate(["SIM-A", "SIM-B"] * 2 + ["isolated"] * 3)}
        result = cold._quota(cold.LIMITS, owners)
        self.assertEqual(result["available_personal"], {"SIM-A": 1, "SIM-B": 1})
        self.assertEqual(result["available_global"], 1)
        for key in cold.LIMITS:
            for value in (0, 8.0, None, 12):
                with self.subTest(key=key, value=value), self.assertRaises(lab.Failure):
                    cold._quota(dict(cold.LIMITS, **{key: value}), owners)
        with self.assertRaises(lab.Failure):
            cold._quota(cold.LIMITS, dict(owners, extra="isolated"))
        with patch.dict(owners, {1: "SIM-A"}), self.assertRaises(lab.Failure):
            cold._quota(cold.LIMITS, owners)

    def test_each_read_flag_and_id_must_match(self):
        client = Mock()
        ids = {f"SIM-Copy-{u}-0{i}": u + str(i) for u in "AB" for i in (1, 2)}
        install = Mock(ids=ids)
        rows = {k: dict(id=v, read=k.endswith("1")) for k, v in ids.items()}
        client.mailbox.side_effect = lambda expected, **opts: {k: rows[k] for k in expected}
        client.get.return_value = dict(total=2, read=1, unread=1)
        self.assertEqual(len(cold._personal(client, install)), 2)
        for label in ids:
            for key, change in (("id", "other"), ("read", not rows[label]["read"])):
                with patch.dict(rows[label], {key: change}), self.assertRaises(lab.Failure):
                    cold._personal(client, install)
        client.get.return_value["unread"] = 2
        with self.assertRaises(lab.Failure):
            cold._personal(client, install)

    def test_delta_required_before_reporting_times(self):
        expected = dict(outcome="unknown", captured_offline=True, reconciled=True, user_available=False,
                        imported=False, resend_approved=False, delta_copies=1, delta_attempts=1, missing_copies=1,
                        missing_attempts=1, missing_base_copies=0, unrecoverable_copies=0,
                        automatic_resends=0, user_available_delta_copies=0)
        cold._check_delta(expected)
        for key, value in expected.items():
            with self.subTest(key=key), self.assertRaises(lab.Failure):
                cold._check_delta(dict(expected, **{key: not value}))

    def test_no_partial_report(self):
        with patch.object(cold.cold_model, "rehearse", side_effect=ValueError("private")), \
                redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(run.main([]), 1)
            self.assertNotIn("private", err.getvalue())
            self.assertEqual(out.getvalue(), "")
