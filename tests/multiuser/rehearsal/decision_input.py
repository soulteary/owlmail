"""T17.5. Accept only a reproducible, still-closed SIM-01 review for decision rehearsal."""
from copy import deepcopy

import context19
import cross_review as qa
from lab import require
from rehearsal_common import require_mock
from signoff import _digest


# Batch 27 offline T17.4, including its own review_sha256. Loopback clocks and
# backup bytes vary, so reconstruct those records against their current inputs.
OFFLINE = "9a4787976e091ad18349332d0e3557b512c98cd5f52c5e75b6b905346737260f"
# Batch 27 Darwin and Linux have the same delivery supplement except for the
# size of generated metadata. Verify the actual size is a positive integer.
DELTA = "96c9d5b93c96c4390db498393b8c295d4c4f3ffec2640426df91ebecb400630a"


def _prior(group):
    # A prior T17.5 output cannot be an input to its own decision.
    require(type(group) is dict, "Expected a rehearsal record")
    return {key: value for key, value in group.items() if key != "T17.5"}


def _lab(lab):
    require(set(lab) == {"backup", "checkpoint", "controls", "delta", "inventory", "measurement",
                         "program", "recovery", "rollback", "temporary_data_removed"},
            "Different recovery scope")
    delta = lab["delta"]
    require(type(delta["preserved_bytes"]) is int and delta["preserved_bytes"] > 0
            and _digest({k: v for k, v in delta.items() if k != "preserved_bytes"}) == DELTA,
            "Different recovery supplement")


def _verify(data, offline, joint, refs):
    require_mock(data)
    base = _prior(offline)
    local = None if joint is None else _prior(joint)
    group = base if local is None else local
    require(_digest(base["T17.4"]) == OFFLINE, "Different offline review")
    if local is not None:
        qa._guard("T17.3", _lab, local["T17.3"]["lab"])
    # Never trust the caller's review or a recomputed checksum by itself.
    expected = qa.review(data, base, local, **refs)
    require(_digest(group["T17.4"]) == _digest(expected)
            and expected["batch"] == 27 and expected["simulation"] == "consistent"
            and expected["target"] == "not_signed" and expected["human_review"] is False
            and expected["human_signatures"] == [] and expected["public_gate"] == "keep_closed"
            and expected["default_mode"] == "standalone", "Different review boundary")

    identity, delivery, recovery = (expected[k] for k in ("identity", "delivery", "recovery"))
    control = group["T16.4"]["roles"]["control"]
    require(control["delivery_id"] == delivery["isolated_control"] == "SIM-F13-Delivery"
            and control["action"] == "isolate_and_block" and control["disposition"] == "unresolved"
            and control["blocked"] is control["isolated"] is True and control["records"] == {}
            and control["resend_approved"] is False, "The isolated control is still unresolved")
    require(delivery["delta_outcome"] == "unknown" and delivery["automatic_resends"] == 0
            and delivery["user_missing"] == recovery["missing"]["user_visible"] == 1
            and recovery["missing"]["after_preservation"] == 0 and recovery["service_resumed"] is False,
            "User visibility must remain separate from preservation")
    # Project only synthetic references and reviewed facts, never approver input.
    return dict(kind="mock", review_batch=expected["batch"], source=expected["source"], platform=expected["platform"],
                review_sha256=expected["review_sha256"], evidence_sha256=expected["evidence_sha256"],
                reviewer_ref=expected["reviewer_ref"], record_refs=sorted(expected["records"]),
                target=expected["target"], target_rechecks=deepcopy(expected["target_rechecks"]),
                subjects=list(identity["subjects"]), policy=identity["policy"], domain_ref=identity["domain_ref"],
                directory_ref=identity["directory_ref"], program=deepcopy(recovery["program"]),
                isolated_control=delivery["isolated_control"], user_missing=delivery["user_missing"],
                delta_outcome=delivery["delta_outcome"], automatic_resends=delivery["automatic_resends"],
                delta_owner_ref=delivery["delta_owner_ref"], storage_owner_ref=delivery["storage_owner_ref"],
                human_review=False, human_signatures=[], import_approved=False, resend_approved=False,
                candidate_approved=False, pilot_approved=False, release_approved=False, deployment_approved=False,
                service_resumed=False, published=False, target_tested=False, public_gate="keep_closed")


def verify(data, offline, joint=None, *, identity_reference=None, delivery_reference=None):
    """Validate this model or one local run. A two-platform packet is checked separately."""
    refs = dict(identity_reference=identity_reference, delivery_reference=delivery_reference)
    return qa._guard("T17.4", _verify, data, offline, joint, refs)
