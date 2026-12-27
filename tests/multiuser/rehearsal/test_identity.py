"""T02.1 regression checks. No process, listening socket or deployment input."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

import context19
import delivery_mock
import identity
import identity_mock
import lab


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.data = context19.load()

    def test_decisions_and_handoff(self):
        result = identity.offline(self.data)
        cases = result["cases"]
        self.assertEqual(len(cases), result["case_count"])
        self.assertEqual(len(cases), 32)
        self.assertEqual(result["assertion_ttl_seconds"], 86400)
        self.assertEqual(result["verified_routes"], {"SIM-Route-A": "SIM-A", "SIM-Route-B": "SIM-B"})
        self.assertEqual(result["assumed_channels"], {"SIM-A": "SIM-BoxA", "SIM-B": "SIM-BoxB"})
        self.assertTrue(all(result["forwarding"].values()))
        self.assertFalse(result["target_tested"])
        self.assertNotIn("@", json.dumps(result))
        self.assertEqual(self.data, context19.load())
        self.assertEqual(cases["before_expiry"]["delivery_state"], "bound")
        for key in ("expired", "email_changed", "email_restored"):
            self.assertEqual(cases[key]["visible"], ["SIM-Existing-A"])
            self.assertEqual(cases[key]["delivery_state"], "verification_required")

    def test_only_fixed_channels_and_notification_routes(self):
        self.data["T02.0"]["channel_b_ref"] = "SIM-BoxA"
        with self.assertRaises(ValueError):
            identity.offline(self.data)
        with patch.dict(delivery_mock.ROUTES, {delivery_mock.RECIPIENT: "SIM-A"}), self.assertRaises(lab.Failure):
            identity.offline(context19.load())

    def test_reject_decision_drift_even_when_counts_match(self):
        source = identity_mock.run(self.data)
        for key, field, value in (
            ("wrong_version", "delivery_state", "bound"), ("auth_timeout", "forwarded", True),
            ("conflict", "history_state", "retained"), ("control_unavailable", "status", 200),
            ("expired", "visible", []), ("verified_b", "visible", ["SIM-Past-B"]),
        ):
            result = deepcopy(source)
            result["cases"][key][field] = value
            with self.subTest(key=key), patch.object(identity_mock, "run", return_value=result):
                with self.assertRaises(lab.Failure):
                    identity.offline(self.data)
        source["cases"]["unknown"] = source["cases"].pop("password")
        with patch.object(identity_mock, "run", return_value=source), self.assertRaises(lab.Failure):
            identity.offline(self.data)

    def test_read_current_ownership_and_reject_extra_binding(self):
        for query in ("UPDATE recipient_route SET revision=3", "UPDATE identity SET subject='local-a'",
                      "INSERT INTO recipient_route VALUES ('main','a2@example.test','bound',1,4)",
                      "UPDATE mailbox SET retired_at=1 WHERE id=1"):
            with self.subTest(query=query), tempfile.TemporaryDirectory() as folder:
                root = Path(folder).resolve()
                (root / "control").mkdir()
                with closing(sqlite3.connect(root / "control/control.sqlite")) as db:
                    db.executescript("""
                        PRAGMA journal_mode=WAL;
                        CREATE TABLE mailbox(id,state,owner_identity_id,retired_at);
                        CREATE TABLE identity(id,subject,namespace,personal_mailbox_id);
                        CREATE TABLE recipient_route(namespace,address,state,revision,mailbox_id);
                        INSERT INTO mailbox VALUES (1,'pending',NULL,NULL),(2,'pending',NULL,NULL),
                                                   (3,'personal',1,NULL),(4,'personal',2,NULL);
                        INSERT INTO identity VALUES (1,'local-a','main',3),(2,'local-b','main',4);
                        INSERT INTO recipient_route VALUES ('main','a@example.test','bound',2,3),
                                                           ('main','b@example.test','bound',2,4);
                    """)
                    self.assertEqual(identity._routes(root, "ab")["SIM-Route-B"]["owner"], "SIM-B")
                    db.execute(query)
                    db.commit()
                    with self.assertRaises(lab.Failure):
                        identity._routes(root, "ab")

    def test_refresh_requires_the_same_copy(self):
        client = Mock()
        client.get.side_effect = lambda *args, verified, **kwargs: dict(
            mailbox_state="ready", delivery_state="bound" if verified else "verification_required",
            history_state="retained" if verified else "none")
        original = {delivery_mock.COPY: {"id": "SIM-Original"}}
        replacement = {delivery_mock.COPY: {"id": "SIM-Replaced"}}
        client.mailbox.side_effect = [original, original, original, replacement]
        with patch.object(identity, "_routes"), self.assertRaises(lab.Failure):
            identity.after_delivery(client, None)


if __name__ == "__main__":
    unittest.main()
