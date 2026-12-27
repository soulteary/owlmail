"""Participant confirmation tests with local fixtures and no network or CLI."""
from copy import deepcopy
import json
import unittest

import context19
import delivery
from history_mock import A, B
import identity
import participants
import policy_matrix
import recovery
import signoff


def synthetic_observations(offline):
    """Small API and storage stand-ins. Only the optional process run observes real requests."""
    matrix = offline["T02.2"]["policies"]["explicit-history"]
    stages, access = {}, {}
    for phase, key in (("rotated", "rotated"), ("reassigned", "reassigned"), ("restart", "reassigned_restart")):
        stage = matrix["stages"][key]
        stages[phase] = dict(owners=stage["owners"], visible={A: stage["A"], B: stage["B"]})
        access[phase] = {subject: dict(visible=shown, hidden=sorted(set(stage["owners"]) - set(shown)))
                         for subject, shown in stage["visible"].items()}
    required = dict(delivery_state="verification_required", history_state="none")
    conflict = dict(delivery_state="conflict", history_state="none")
    old = {A: conflict, B: conflict}
    bound = dict(delivery_state="bound", history_state="retained")
    routes = {"SIM-Route-A": dict(owner=A), "SIM-Route-B": dict(owner=B)}
    assertions = {event: dict(required, visible=["SIM-Copy-B-01"]) for event in participants.CHANGES}
    change = dict(same_copy=True, routes=routes, assertions=assertions)
    auth = dict(kind="mock", target_tested=False, routes=routes, after_delivery=change)
    history = dict(kind="mock", claim_policy="explicit-history", target_tested=False, release_approved=False,
                   public_gate="keep_closed", pilot_approved=False, original_restart_matches=True, recovery_matches=True,
                   verified_new_addresses_match=True, hidden_status=404, access=access,
                   history=dict(stages=stages, stable_ids=True), old_claims_blocked=old, old_claims_reassigned=old,
                   current={A: bound, B: dict(delivery_state="bound", history_state="none")},
                   audit=dict(old_claims_conflict=True, routes=matrix["routes"]),
                   rotation=dict(independent_mock_proofs=True, before_verification={A: required, B: required},
                                 verified_before_edit={A: bound, B: conflict}))
    receipt = dict(offline["T16.1"], transport="implicit_tls_loopback")
    snap = dict(same_ids=True, upstream_matches=True, visible={A: 2, B: 2}, cross_read_status=404,
                delivery_ref="SIM-Delivery-01", attempts=1, copies=1, ics_sha256=receipt["ics_sha256"])
    restore = dict(restored=True, restart_matches=True, rollback_matches=True,
                   snapshot=snap, backup=dict(ics_sha256=receipt["ics_sha256"]))
    return {"T02.1": auth, "T02.2": history, "T16.1": receipt, "T17.1": restore}


class ParticipantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = context19.load()
        cls.reference = signoff.run()
        cls.offline = {"T02.1": identity.offline(cls.data), "T02.2": policy_matrix.offline(cls.data),
                       "T16.1": delivery.offline(cls.data), "T17.1": recovery.offline(cls.data)}
        cls.loopback = synthetic_observations(cls.offline)

    def test_independent_masked_records(self):
        for live, source in ((False, self.offline), (True, self.loopback)):
            entry = deepcopy(source)
            result = participants.review(self.data, self.reference, entry, live=live)
            self.assertEqual(set(result), {A, B})
            self.assertEqual(source, entry)
            self.assertNotEqual(result[A]["record_ref"], result[B]["record_ref"])
            self.assertNotEqual(result[A]["channel_ref"], result[B]["channel_ref"])
            for subject in (A, B):
                record = result[subject]
                self.assertEqual(record["subject"], subject)
                self.assertIs(record["human_confirmed"], False)
                self.assertIs(record["target_tested"], False)
                self.assertEqual(record["source"], "loopback" if live else "offline")
                expected, observed = record["expected"], record["observed"]
                self.assertEqual(expected, observed)
                self.assertEqual(observed["visible_before"], observed["visible_after"])
                self.assertEqual(observed["hidden_before"], observed["hidden_after"])
                self.assertEqual(len(observed["hidden_before"]), 4)
                self.assertEqual(len(observed["hidden_final"]), 5)
                self.assertEqual(len(observed["visible_final"]), 2)
            self.assertIn("SIM-Copy-A-01", result[B]["observed"]["hidden_final"])
            self.assertEqual(result[B]["current_route"], result[A]["original_route"])
            for marker in ("@", "local-", "Mock content", "transactionId", str(context19.REPO)):
                self.assertNotIn(marker, json.dumps(result))

    def reject(self, variants, *, live=False):
        for path, value in variants:
            source = deepcopy(self.loopback if live else self.offline)
            target = source
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                participants.review(self.data, self.reference, source, live=live)

    def test_missing_or_impersonated_record_blocks_both(self):
        for field, value in (("record_ref", "SIM-Participant-A"), ("channel_ref", "SIM-BoxA"),
                             ("human_confirmed", True), ("subject", A), ("policy", "verified-email"),
                             ("run_ref", "SIM-Other"), ("current_address", "private")):
            ref = deepcopy(self.reference)
            ref["participants"][B][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError) as err:
                participants.review(self.data, ref, self.offline)
            self.assertNotIn("private", str(err.exception))
        ref = deepcopy(self.reference)
        del ref["participants"][B]
        with self.assertRaises(ValueError):
            participants.review(self.data, ref, self.offline)

    def test_change_of_address_and_old_proof(self):
        self.reject([(("T02.1", "assumed_channels", A), "SIM-BoxB"),
                     (("T02.1", "cases", "email_restored", "delivery_state"), "bound"),
                     (("T02.2", "configured_policy"), "verified-email")])
        self.reject([(("T02.2", "current", B, "history_state"), "retained"),
                     (("T02.1", "after_delivery", "assertions", "expired", "visible"), []),
                     (("T02.2", "rotation", "verified_before_edit", B, "delivery_state"), "bound"),
                     (("T02.2", "rotation", "before_verification", A, "delivery_state"), "bound")], live=True)

    def test_same_counts_cannot_hide_cross_mailbox_change(self):
        self.reject([(("T02.2", "access", "rotated", A, "visible"), ["SIM-Copy-B-01"]),
                     (("T02.2", "history", "stages", "reassigned", "owners", "SIM-Past-A"), B),
                     (("T02.2", "access", "restart", B, "hidden"), ["SIM-Past-A"] * 5),
                     (("T02.2", "history", "stages", "rotated", "owners", "SIM-Past-B"), "pending"),
                     (("T02.2", "history", "stable_ids"), False)], live=True)

    def test_delivery_and_recovered_views_must_agree(self):
        self.reject([(("T16.1", "owner"), A), (("T16.1", "record", "copy_id"), "SIM-Copy-A-01"),
                     (("T17.1", "backup", "ics_sha256"), "0" * 64)])
        self.reject([(("T17.1", "snapshot", "visible", B), 3), (("T17.1", "snapshot", "same_ids"), False),
                     (("T17.1", "snapshot", "delivery_ref"), "SIM-Wrong"),
                     (("T17.1", "rollback_matches"), False)], live=True)


if __name__ == "__main__":
    unittest.main()
