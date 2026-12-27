"""Offline coverage of the SIM-01 handoff and the content of personal views."""
from copy import deepcopy
import unittest
from unittest.mock import Mock, call, patch

import context19
from history_mock import A, B
from lab import Failure
import reassignment as rotation
import run
import signoff


class Reassignment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = run.run()["offline"]
        cls.reference = signoff.run()["ownership"]
        cls.policy = cls.tasks["T02.2"]["policies"]["explicit-history"]

    def test_matrix_must_match_original_routes_and_first_notification(self):
        for path, value in (
            (("configured_policy",), "verified-email"), (("pilot_approved",), True),
            (("policies", "explicit-history", "continuous_proofs"), 1),
            (("policies", "verified-email", "comparison_only"), False),
            (("policies", "explicit-history", "copies", "SIM-Copy-B-01", "route"), "SIM-Route-A"),
            (("policies", "explicit-history", "copies", "SIM-Past-A", "reopened"), B),
            (("policies", "explicit-history", "audit", 2, "backup_ref"), "SIM-Backup-1"),
        ):
            matrix = deepcopy(self.tasks["T02.2"])
            node = matrix
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(Failure):
                rotation.primary(matrix, self.reference, self.tasks["T02.1"], self.tasks["T16.1"])

    def test_no_binding_without_fresh_evidence(self):
        client = Mock()
        client.get.return_value = dict(mailbox_state="ready", delivery_state="verification_required",
                                       history_state="none")
        with patch.object(rotation.history, "_rotate", return_value={}), self.assertRaises(Failure):
            rotation.rotate(client)
        self.assertEqual(client.get.call_args_list, [
            call("/me/mailbox", "a", alias="a2", verified=False),
            call("/me/mailbox", "b", alias="a", verified=False),
        ])

    def test_new_holder_must_not_see_prior_history_status(self):
        client = Mock()
        client.get.return_value = dict(mailbox_state="ready", delivery_state="bound", history_state="retained")
        with self.assertRaises(Failure):
            rotation.current(client)

    def test_original_and_reassigned_views_cover_all_hidden_copies(self):
        expected = self.policy["stages"]["reassigned_restart"]
        ids = {k: str(i) for i, k in enumerate(sorted(expected["owners"]))}
        by_id = {v: k for k, v in ids.items()}
        client = Mock()
        client.mailbox.side_effect = lambda user, labels, **kw: {k: {"id": ids[k]} for k in labels}
        client.get.side_effect = lambda path, user, id, **kw: dict(subject=by_id[id], id=id)
        summary = rotation.access(client, ids, expected, reassigned=True)
        self.assertEqual(client.get.call_count, 8)
        self.assertEqual(client.http.call_count, 40)
        for user, subject, address in (("a", A, "a2"), ("b", B, "a")):
            self.assertEqual(summary[subject]["visible"], expected["visible"][subject])
            for label in summary[subject]["hidden"]:
                for verified, alias in ((False, user), (True, address)):
                    for url in ("/emails/{id}", "/emails/{id}/raw"):
                        client.http.assert_any_call("GET", url, user, id=ids[label], status=404,
                                                    alias=alias, verified=verified)
        ids["SIM-Past-A"] = ids["SIM-Past-B"]
        with self.assertRaises(Failure):
            rotation.access(client, ids, expected)

    def test_checkpoint_join_rejects_consistent_counts_with_wrong_evidence(self):
        receipt = self.tasks["T16.1"]
        model = self.policy
        stages, views = {}, {}
        for name, key in rotation.STAGES.items():
            row = model["stages"][key]
            stages[name] = dict(owners=row["owners"], visible={A: row["A"], B: row["B"]},
                                isolated=row["isolated"], pending=row["pending"])
            if name != "pending":
                views[name] = {k: dict(visible=v, hidden=sorted(set(row["owners"]) - set(v)))
                               for k, v in row["visible"].items()}
        copies = {k: dict(owner=v["reopened"], route=v["route"], body_sha256=v["sha256"])
                  for k, v in model["copies"].items()}
        history = dict(stages=stages, copies=copies, ics_sha256=receipt["ics_sha256"],
                       stable_ids=True, stable_eml=True, stable_mailboxes=True, stable_envelopes=True)
        original = {u: dict(owner="SIM-" + u, revision=2, state="bound") for u in ("A", "B")}
        blocked = {u: dict(v, revision=3, state="blocked") for u, v in original.items()}
        checkpoints = {ref: dict(files_match=True, operator_records=count,
                                 routes={"SIM-Route-" + k: v for k, v in snapshot.items()})
                       for ref, snapshot, count in (("SIM-Backup-1", original, 0), ("SIM-Backup-2", blocked, 2))}
        transitions = [dict(row, from_revision=rev, state=state) for row, rev, state in
                       zip(model["audit"], (2, 2, 3), ("blocked", "blocked", "bound"))]
        actions = [dict(action=r["action"], route=r["route"], revision=r["revision"], audited=True)
                   for r in transitions]
        audit = dict(transitions=transitions, checkpoints=checkpoints, operator_records=3, actions=actions,
                     routes=model["routes"], subjects_unchanged=True, old_claims_conflict=True)
        rotation.reconcile(model, history, audit, views, receipt)
        for path, value in (
            (("history", "copies", "SIM-Copy-A-01", "owner"), B),
            (("history", "stages", "rotated", "owners", "SIM-Past-A"), B),
            (("views", "restart", B, "visible"), ["SIM-Copy-B-01", "SIM-Copy-A-01"]),
            (("audit", "transitions", 2, "backup_ref"), "SIM-Backup-1"),
            (("audit", "checkpoints", "SIM-Backup-2", "routes", "SIM-Route-A", "revision"), 2),
        ):
            altered = deepcopy(dict(history=history, audit=audit, views=views))
            node = altered
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(Failure):
                rotation.reconcile(model, altered["history"], altered["audit"], altered["views"], receipt)

    def test_list_and_detail_must_agree_on_copy_id(self):
        expected = self.policy["stages"]["reassigned"]
        ids = {k: str(i) for i, k in enumerate(expected["owners"])}
        client = Mock()
        client.mailbox.return_value = {"SIM-Copy-A-01": {"id": ids["SIM-Copy-A-01"]}}
        client.get.return_value = dict(subject="SIM-Copy-A-01", id=ids["SIM-Copy-B-01"])
        with self.assertRaises(Failure):
            rotation.access(client, ids, expected)


if __name__ == "__main__":
    unittest.main()
