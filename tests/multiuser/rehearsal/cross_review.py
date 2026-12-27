"""T17.4. Reconcile the current SIM-01 inputs, without a signing or release path."""
from copy import deepcopy
from math import isfinite

import context19
import cold_checkpoint
import freeze
from lab import Failure, require
import qa_delivery
import qa_identity
import qa_recovery
from rehearsal_common import FIXTURE_SHA256, require_mock
import release_review
from signoff import _digest


# Canonical, per-stage Batch 26 offline values. Identify the first broken handoff.
BASE = {
    "T02.1": "0873c23641ce718f82cf42ff32ac0004d91572535e6c3fcd1dbc934924ab4047",
    "T02.2": "4606da2b30ac083ad8228019a6f0c28e9e6bf869bc1f081ac29c41864d020a24",
    "T02.3": "30d5c67e42d454fb3e0ec97c7a250ee4a4b6de65358326a3651163e05fc9b3ce",
    "T16.1": "6c38bf59f09dee6ea46db4f7bdffc39fe3be023eee2d675e4e327d7f4a8aadbe",
    "T16.2": "740b09181fe7c2e44cb88a5e9bca9c691075981dd0025a7ccc1a5d03a3d03e66",
    "T16.3": "4ba7729d39ea52a639631fc5d95b2711430ff899ebf92d5549b05d11d4501d72",
    "T16.4": "4e49f326d7878e6bb5f472ac975e7e75b0281f797f892c22dee8ba498795fe67",
    "T17.1": "65bcb421acb7b0efea77af0357a58f43a17ef3e7161a32a8f78d61c346dc806b",
    "T17.2": "5153dbf54f31e94976145995db4cdd4284ec99a8c03602223bd48fb01f6f9e6d",
    "T17.3": "c2a74f701cd8e04a4d4f0b79df8bca3d8f2352bb26acc707ff15006231aa9ad9",
}
HANDOFF = {"T02.3": "review_sha256", "T16.4": "review_sha256", "T17.2": "record_sha256",
           "T17.3": "record_sha256"}
LAB_FIELDS = {"bodies_verified", "first_restart_matches", "gated_refused", "gid", "isolated", "kind", "owners",
              "platform", "release_approved", "route_audit", "settings_check", "sha256", "target_tested",
              "temporary_data_removed", "uid", "verified_email_refused"}
RECHECK = {
    "T02.3": ["identity_source", "domain_and_policy_scope", "independent_participants"],
    "T16.4": ["target_queue_and_writeback", "sender_and_receiver", "operational_signatures"],
    "T17.2": ["exact_release_artifacts", "target_configuration_and_capacity"],
    "T17.3": ["target_media_and_objectives", "delta_import_and_user_visibility"],
    "T17.4": ["independent_human_review"],
}
CLOSED = dict(target_tested=False, target_verified=False, release_approved=False, pilot_approved=False,
              deployment_approved=False, candidate_approved=False, public_release_approved=False,
              published=False, live_switch=False, public_gate="keep_closed", human_confirmed=False,
              human_review_performed=False, human_signatures=[], approved_policies=[], resend_approved=False,
              release_candidate_frozen=False, ingress_reopened=False, service_resumed=False)


class ReturnTo(Failure):
    """Report only a fixed task identifier, never a caller-supplied field or path."""
    def __init__(self, stage):
        self.stage = stage
        super().__init__("SIM-01 evidence mismatch. Recheck " + stage)


def _guard(stage, fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ReturnTo:
        raise
    except (Failure, ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, RecursionError):
        raise ReturnTo(stage) from None


def _closed(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in CLOSED:
                expected = CLOSED[key]
                require(type(item) is type(expected) and item == expected, "Not a closed rehearsal")
            _closed(item)
    elif isinstance(value, list):
        for item in value:
            _closed(item)
    elif isinstance(value, float):
        require(isfinite(value), "Non-finite evidence")


def _envelope(data, group, key, source):
    row = group[key]
    require(type(row) is dict, "Missing evidence")
    _closed(row)
    if key in HANDOFF:
        for name in ("environment_ref", "run_ref", "config_ref"):
            require(row[name] == data["common"][name], "Different SIM-01 context")
        field = HANDOFF[key]
        require(row["kind"] == "mock" and row["task"] == key and row["source"] == source
                and row["inventory_sha256"] == FIXTURE_SHA256 and row["public_gate"] == "keep_closed"
                and row[field] == _digest({k: v for k, v in row.items() if k != field}), "Changed evidence record")
    return _digest(row)


def _stage(data, group, key, source):
    digest = _envelope(data, group, key, source)
    if source == "offline":
        require(digest == BASE[key], "Changed model")
    return digest


def _roles(data, group):
    identity = group["T02.3"]
    roles = group["T16.4"]["roles"]["records"]
    qa = data["common"]["reviewer_ref"]
    people = list(identity["participants"].values()) + list(identity["authorities"].values()) + list(roles.values())
    names = {r.get("subject") or r["owner_ref"] for r in people}
    duties = {v for node in ("T02.0", "T16.0", "T17.0") for k, v in data[node].items() if k.endswith("_owner_ref")}
    require(qa == roles["independent"]["owner_ref"] == identity["scope"]["reviewer_ref"]
            == identity["decision"]["reviewer_ref"] and qa not in duties
            and len({r["record_ref"] for r in people}) == len(people) == len(names) == 7,
            "Incompatible participant or reviewer roles")
    return {r["record_ref"]: _digest(r) for r in people}


def _freeze(group, hashes):
    row = group["T17.2"]
    require(row["sources"] == {k: hashes[k] for k in freeze.TASKS}
            and row["identity_review_sha256"] == group["T02.3"]["review_sha256"]
            and row["delivery_review_sha256"] == group["T16.4"]["review_sha256"], "Stale freeze")


def _recovery(data, group, hashes):
    row = group["T17.3"]
    expected = cold_checkpoint._record(data, group, model=row["model"], lab=row["lab"])
    require(_digest(row) == _digest(expected)
            and row["sources"] == {k: hashes[k] for k in cold_checkpoint.TASKS}
            and row["freeze_sha256"] == group["T17.2"]["record_sha256"], "Stale recovery")


def _links(data, group, source):
    hashes = {k: _guard(k, _stage, data, group, k, source) for k in BASE}
    allowed = set(BASE) | (LAB_FIELDS if source == "loopback" else set())
    if set(group) - {"T17.4"} != allowed:
        raise ReturnTo("T17.4")
    if source == "loopback":
        for key in ("uid", "gid", "bodies_verified", "isolated"):
            if type(group[key]) is not int or group[key] <= 0:
                raise ReturnTo("T17.2")
    _guard("T17.2", _freeze, group, hashes)
    _guard("T17.3", _recovery, data, group, hashes)
    return hashes


def _controls(data, stages):
    """Independently corrupt individual copies, including records with a fresh checksum."""
    trials = (
        ("missing_identity", "T02.3", None, None),
        ("wrong_environment", "T02.3", "environment_ref", "SIM-Other"),
        ("wrong_run", "T16.4", "run_ref", "SIM-Other"),
        ("wrong_config", "T17.2", "config_ref", "SIM-Other"),
        ("wrong_inventory", "T17.3", "inventory_sha256", "0" * 64),
        ("fabricated_signature", "T16.4", "human_signatures", ["SIM-Other"]),
        ("claimed_publication", "T17.2", "published", True),
        ("claimed_resume", "T17.3", "service_resumed", True),
    )
    blocked = {}
    for name, key, field, value in trials:
        altered = dict(stages)
        if field is None:
            del altered[key]
        else:
            row = deepcopy(stages[key])
            row[field] = value
            row[HANDOFF[key]] = _digest({k: v for k, v in row.items() if k != HANDOFF[key]})
            altered[key] = row
        try:
            # Exercise the envelope checks before comparing against the static model.
            _envelope(data, altered, key, "offline")
        except (KeyError, Failure):
            blocked[name] = key
        else:
            raise Failure("Inconsistent SIM-01 evidence accepted")
    return blocked


def review(data, offline, joint=None, *, identity_reference=None, delivery_reference=None):
    _guard("T17.0", require_mock, data)
    source = "offline" if joint is None else "loopback"
    group = offline if joint is None else joint
    hashes = _links(data, offline, "offline")
    if joint is not None:
        hashes = _links(data, joint, source)
    records = _guard("T17.4", _roles, data, group)
    identity = _guard("T02.3", qa_identity.verify, data, offline, joint, reference=identity_reference)
    delivery = _guard("T16.4", qa_delivery.verify, data, offline, joint, reference=delivery_reference)
    recovery = _guard("T17.3", qa_recovery.verify, data, offline, joint)
    cfg = data["common"]
    require(identity["reviewer_ref"] == delivery["reviewer_ref"] == cfg["reviewer_ref"]
            and delivery["storage_owner_ref"] == recovery["storage_owner_ref"] == data["T17.0"]["storage_owner_ref"]
            and delivery["user_missing"] == recovery["missing"]["user_visible"] == 1,
            "Independent observations differ")
    refs = _guard("T17.0", release_review.references, context19.REPO)
    row = dict(task="T17.4", batch=27, kind="mock", source=source, environment_ref=cfg["environment_ref"],
               run_ref=cfg["run_ref"], config_ref=cfg["config_ref"], reviewer_ref=cfg["reviewer_ref"],
               inventory_sha256=FIXTURE_SHA256, sources=hashes, evidence_sha256=_digest(hashes),
               inventory_sections={k: _digest(data[k]) for k in ("T02.0", "T16.0", "T17.0")},
               records=records, historical_references_sha256=_digest(refs), default_mode=refs["default_mode"],
               platform=None if joint is None else joint["platform"], identity=identity, delivery=delivery,
               recovery=recovery, blocked_controls=_controls(data, offline), simulation="consistent",
               target="not_signed", target_rechecks=deepcopy(RECHECK), human_review=False,
               candidate_approved=False, deployment_approved=False, release_approved=False, pilot_approved=False,
               human_signatures=[], published=False, service_resumed=False, target_tested=False,
               public_gate="keep_closed")
    _closed(row)
    return dict(row, review_sha256=_digest(row))
