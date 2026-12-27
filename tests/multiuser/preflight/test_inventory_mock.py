"""The SIM-01 inventory never establishes a target deployment fact."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import check
import dispatch
import inventory_mock as inventory
import signoff


class InventoryMockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.read(check.HERE / "mock.json")
        cls.identity = signoff.run()
        cls.batch = dispatch.run()
        cls.report = inventory.run()

    def test_mock_only(self):
        r = self.report
        self.assertEqual(r, json.loads(json.dumps(inventory.run())))
        self.assertEqual((r["kind"], r["environment_ref"], r["run_ref"]), ("mock", "SIM-Orchard", "SIM-01"))
        self.assertEqual(r["public_gate"], "keep_closed")
        self.assertNotIn("@", json.dumps(r))
        for key in ("target_tested", "release_approved", "pilot_approved", "live_delivery"):
            self.assertIs(r[key], False)
        for item in r["tasks"].values():
            self.assertEqual(item["target"]["status"], "not_signed")
            self.assertFalse(item["target"]["human_signatures"])
            self.assertTrue(item["target"]["required"])

    def test_rotated_routes_and_ownership(self):
        identity = self.report["tasks"]["T02.0"]
        self.assertFalse(identity["u1"]["independent_control_proven"])
        self.assertEqual(identity["target"]["approved_policies"], [])
        self.assertEqual(identity["copies"], {"SIM-A": 2, "SIM-B": 2, "isolated": 3})
        self.assertEqual(identity["routes"]["SIM-Route-B"], dict(state="blocked", revision=3, future_owner=None))
        self.assertEqual(identity["routes"]["SIM-Route-A"]["future_owner"], "SIM-B")
        active = self.report["tasks"]["T16.0"]["simulation"]["active_routes"]
        self.assertEqual(active, {"SIM-A": "SIM-Route-A2", "SIM-B": "SIM-Route-A"})
        self.assertEqual(active, {k: r["current_route"] for k, r in identity["participants"].items()})

    def test_legacy_lab_and_mock_native_leave_target_unknown(self):
        delivery = self.report["tasks"]["T16.0"]
        self.assertEqual(delivery["u2"]["delivery_mode"], "legacy")
        self.assertEqual(delivery["simulation"]["delivery_mode"], "native")
        self.assertEqual(delivery["simulation"]["receipts_by_subject"], {"SIM-A": 4, "SIM-B": 4})
        self.assertEqual(delivery["simulation"]["fault_outcomes"]["unknown"], 3)
        self.assertIsNone(delivery["target"]["delivery_mode"])
        self.assertEqual(set(delivery["conditional_work"]), {"N01", "N02", "N03", "N04"})
        self.assertEqual(delivery["scheduled"], [])

    def test_unsigned_and_independent_only(self):
        for path, value in [(("participants", "SIM-B", "channel_ref"), "SIM-BoxA"),
                            (("participants", "SIM-A", "human_confirmed"), True),
                            (("scope", "approved_policies"), ["explicit-history"]),
                            (("decision", "human_signatures"), ["signed"]),
                            (("run_ref",), "SIM-02")]:
            review = deepcopy(self.identity)
            node = review
            for field in path[:-1]:
                node = node[field]
            node[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                inventory._identity(self.data, review)

    def test_no_delivery_to_replaced_route(self):
        ownership = deepcopy(self.identity["ownership"])
        ownership["routes"][self.identity["participants"]["SIM-B"]["original_address"]]["state"] = "bound"
        with self.assertRaisesRegex(ValueError, "Recipient mapping"):
            inventory._delivery(self.data, self.report["tasks"]["T02.0"], self.batch, ownership)

    def test_lab_inputs_must_be_reviewed_again_after_changes(self):
        read = Path.read_text
        for changed in inventory.LAB:
            def drift(path, **kwargs):
                return read(path, **kwargs) + ("drift" if path.as_posix().endswith(changed) else "")

            with self.subTest(file=changed), patch.object(Path, "read_text", drift), self.assertRaises(ValueError):
                inventory._verify_lab(check.HERE.parents[2])

    def test_reject_target_and_arguments_without_disclosure(self):
        target = check.read(check.HERE / "target.example.json")
        for args, status in (([], 1), (["private-input"], 2)):
            with patch.object(check, "read", return_value=target), patch.object(signoff, "run") as replay, \
                    redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(dispatch.cli(args, inventory.run), status)
                replay.assert_not_called()
                self.assertEqual(stdout.getvalue(), "")
                self.assertNotIn("private-input", stderr.getvalue())
