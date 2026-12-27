"""Compare the SIM-01 identity and delivery inventory with the fixed U0–U2 lab."""
from collections import Counter
from hashlib import sha256
import sys

import check
import delivery_review
import dispatch
import signoff
from dispatch import require
from rehearsal_common import FIXTURE_SHA256, require_mock

# The reviewed facts below describe these exact lab inputs. Require a new review
# if a script, worker configuration or version pin changes. Normalize newlines.
LAB = {
    "examples/multiuser/u0/versions.json": "19e473423a68f86533c3693250d36cc8885db25e3b94279d5d226734f86c0c57",
    "examples/multiuser/u0/compose.yaml": "ed7cb209d1dc7f20b82ce6d8a661e8d603b8333fb158db5af333d3b3b9768726",
    "examples/multiuser/u0/prepare.py": "8f9e10d4c833997b55e4933a962e1dda683c32d47b3fef8373de83706dee62f9",
    "tests/multiuser/browser.cjs": "d09bd2f55f5eab9a450dc855f5e552907157a79c0789a1bfce5028ca60fbb13b",
    "tests/multiuser/phorge/configure.php": "fb89d71868e4788b2e92339cfc4464eb844c4283017e329f63dbbfbd73e56526",
    "tests/multiuser/phorge/control": "5fbd6c6815b238953233c2ae096d034c1e874e789c5e6d91cf04f6aab024e46a",
}


def _identity(data, review):
    cfg, common = data["T02.0"], data["common"]
    scope, decision = review["scope"], review["decision"]
    require(review["kind"] == "mock" and review["inventory_sha256"] == FIXTURE_SHA256
            and all(review[k] == common[k] for k in ("environment_ref", "run_ref", "config_ref"))
            and not review["target_tested"] and not review["release_approved"]
            and review["public_gate"] == "keep_closed" and not scope["approved_policies"]
            and not scope["domain_wide"] and decision["target"] == "not_signed"
            and not decision["human_signatures"], "Wrong sign-off scope")
    routes = review["ownership"]["routes"]
    participants = {}
    for role in ("a", "b"):
        subject = cfg["participant_" + role + "_ref"]
        record = review["participants"][subject]
        current = routes[record["current_address"]]
        require(record["human_confirmed"] is False and record["channel_ref"] == cfg["channel_" + role + "_ref"]
                and current["state"] == "bound" and current["owner"] == subject, "Wrong holder")
        participants[subject] = dict(channel_ref=record["channel_ref"], human_confirmed=False,
                                     original_route=routes[record["original_address"]]["id"],
                                     current_route=current["id"])
    counts = Counter(row["reopened"] for row in review["ownership"]["copies"].values())
    require(counts == {"SIM-A": 2, "SIM-B": 2, "isolated": 3}, "History changed")
    # A blocked route keeps its audit owner but has no future delivery recipient.
    final = {r["id"]: dict(state=r["state"], revision=r["revision"],
                           future_owner=r["owner"] if r["state"] == "bound" else None)
             for r in routes.values()}
    return dict(participants=participants, routes=final, copies=dict(counts),
                namespace_ref=cfg["namespace_ref"], claim_policy=cfg["claim_policy"],
                domain_ref=cfg["domain_ref"], identity_source=review["identity_source"],
                proxy_ref=cfg["trusted_proxy_ref"], comparison_only=scope["comparison_only"],
                u1=dict(verification="shared_mailpit", independent_control_proven=False),
                target=dict(status="not_signed", approved_policies=[], human_signatures=[],
                            required=decision["target_evidence_required"]))


def _delivery(data, identity, batch, ownership):
    cfg = data["T16.0"]
    review = delivery_review.review(data, batch)
    # Count only the post-rotation routing exercise under the simulated policy.
    # The single earlier invitation and the comparison policy are separate.
    business = batch["tasks"]["T16.2"]
    receipts = business["policies"][identity["claim_policy"]]["receipts"]
    routes = ownership["routes"]
    require(business["verified_routes"] == {address: r["owner"] for address, r in routes.items()
                                            if r["state"] == "bound"}, "Recipient mapping changed")
    active = {subject: routes[address]["id"] for address, subject in business["verified_routes"].items()}
    require(active == {k: v["current_route"] for k, v in identity["participants"].items()},
            "Participant and receipt routes disagree")
    return dict(u2=dict(delivery_mode="legacy", consumption="scripted_sql_workers",
                        adapter="u2-only", smtp_backend="owlmail-only", native_ledger_proven=False),
                simulation=dict(**cfg, active_routes=active,
                                receipts_by_subject=dict(Counter(r["subject"] for r in receipts)),
                                fault_outcomes=review["fault_outcomes"], unresolved_control=review["quarantined_control"],
                                live_switch=review["withdrawal"]["live_switch"]),
                target=dict(status=review["target"], delivery_mode=None, human_signatures=[],
                            required=["deployed_versions", "effective_mode", "worker_leases",
                                      "metamta_primary", "ledger_and_projection", "sole_tls_backend",
                                      "receipt_reconciliation"]),
                conditional_work=dict(N01="migrations_and_outbox", N02="consumers_leases_and_conduit",
                                      N03="ledger_projection_and_sole_tls_backend", N04="alerts_and_cutover"),
                trigger="only_for_confirmed_target_gaps", scheduled=[])


def _verify_lab(root):
    for path, digest in LAB.items():
        require(sha256((root / path).read_text(encoding="utf-8").encode()).hexdigest() == digest,
                "Recheck the lab baseline")


def run():
    data = check.read(check.HERE / "mock.json")
    require_mock(data)
    _verify_lab(check.HERE.parents[2])
    reviewed = signoff.run()
    identity = _identity(data, reviewed)
    delivery = _delivery(data, identity, dispatch.run(), reviewed["ownership"])
    common = data["common"]
    return dict(kind="mock", environment_ref=common["environment_ref"], run_ref=common["run_ref"],
                config_ref=common["config_ref"], inventory_sha256=FIXTURE_SHA256, lab_sha256=LAB.copy(),
                public_gate="keep_closed", target_tested=False, release_approved=False, pilot_approved=False,
                live_delivery=False, tasks={"T02.0": identity, "T16.0": delivery})


if __name__ == "__main__":
    sys.exit(dispatch.cli(sys.argv[1:], run))
