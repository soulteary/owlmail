"""T17.2–5. Compare local SIM-01 evidence. No approval or external input path."""
from hashlib import sha256
import json
import sys

import check
import delivery_review
import dispatch
import rehearse
import restore_mock
import signoff
from dispatch import require
from rehearsal_common import FIXTURE_SHA256, require_mock


def digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def references(root):
    version = (root / "VERSION").read_text(encoding="utf-8").strip()
    schema = check.read(root / "openapi/multiuser.json")
    prior = check.read(root / "tests/multiuser/review.json")
    pins = check.read(root / "examples/multiuser/u0/versions.json")
    paths = schema["paths"]
    operations = sum(len(group) for group in paths.values())
    require(version and version == schema["info"]["version"] and schema["x-owlmail-public-startup-gated"] is True
            and (len(paths), operations) == (26, 28), "Public contract changed")
    require(prior["decision"] == "keep_public_gate_closed" and prior["default_mode"] == "standalone"
            and prior["pending"] == ["T02", "T16", "T17"], "Review scope changed")
    require(pins["gorge"] == "e9ca3b7af2cc8914207fc22ffb499f5069d3364c"
            and pins["phorge"] == "e2eab00eb21ee9ff04b66b27ea835673f3e6027b", "Recheck delivery versions")
    return dict(source_version=version, default_mode=prior["default_mode"], pending=prior["pending"],
                public_startup_gated=True, openapi_paths=len(paths), operations=operations,
                historical_pins=pins, prior_review_sha256=digest(prior), openapi_sha256=digest(schema))


def freeze(data, artifacts):
    require_mock(data)
    row, common = data["T17.0"], data["common"]
    require(artifacts["candidate_sha256"] == row["candidate_sha256"] != artifacts["gated_sha256"]
            and artifacts["gated_sha256"] == row["gated_sha256"] and artifacts["build_only"] is True
            and artifacts["platform_label"] == row["platform"] and artifacts["builder_ref"] == row["builder_ref"]
            and artifacts["manifest_ref"] == row["manifest_ref"] and artifacts["run_ref"] == common["run_ref"]
            and artifacts["config_ref"] == common["config_ref"] and artifacts["source"] == "ASCII literals without newline"
            and all(artifacts[k] is False for k in ("published", "oci", "product_built", "executable")),
            "Only fixture artifacts are in scope")
    return dict(task="T17.2", kind="mock", fixture_pair=artifacts, release_candidate_frozen=False,
                requires=["target_identity_signatures", "target_delivery_signatures", "exact_artifact_retest"])


def verify_restore(data, identity, batch, initial, restore):
    row = data["T17.0"]
    require(restore["kind"] == "mock" and restore["task"] == "T17.3"
            and restore["inventory_sha256"] == FIXTURE_SHA256 and restore["public_gate"] == "keep_closed"
            and all(restore[k] == data["common"][k] for k in ("run_ref", "config_ref", "environment_ref"))
            and restore["candidate_sha256"] == row["candidate_sha256"]
            and all(restore[k] is False for k in ("ingress_open", "timing_measured", "target_tested", "release_approved")),
            "Invalid restore scope")
    point, old = restore["checkpoint"], initial["T17.1"]["backup"]
    require(point["delivery_id"] == batch["preflight_delivery_id"] == initial["T16.1"]["record"]["delivery_id"]
            and point["state_sha256"] == old["restored_state_sha256"] and point["ics_sha256"] == old["ics_sha256"],
            "Different recovery points")
    frozen, backup = restore["freeze"], restore["backup"]
    require(frozen["writers"] == frozen["in_flight"] == frozen["unknown"] == 0 and frozen["ingress_open"] is False
            and frozen["order"] == list(restore_mock.STOP) and backup["files"] == 26 and backup["initial_copies"] == 12
            and backup["root_ref"] == row["restore_target_ref"] and all(backup[k] is True for k in
                ("source_unchanged", "backup_unchanged", "local_owner_and_modes_match", "settings_refs_only")),
            "Unsafe backup boundary")
    graph, ownership = restore["recovery"], identity["ownership"]
    routes = {addr: [r["owner"] if r["state"] == "bound" else "blocked", r["revision"]]
              for addr, r in ownership["routes"].items()}
    require(graph["routes"] == routes and {a: v[0] for a, v in routes.items() if v[0] != "blocked"}
            == batch["tasks"]["T16.2"]["verified_routes"], "Restored mapping drift")
    require(graph["copies"] == restore_mock.expected_copies(data), "Restored content or metadata changed")
    require(len(ownership["copies"]) == 7 and len(graph["copies"]) == 11 and graph["order"] == list(restore_mock.ORDER)
            and graph["deleted"] == ["SIM-Deleted", "SIM-Expired"] and not set(graph["deleted"]).intersection(graph["copies"])
            and (graph["retained"], graph["pending"], graph["deferred"]) == (3, 1, 1)
            and graph["limits"] == restore_mock.LIMITS and restore["restart_matches"] and restore["rollback_matches"],
            "Recovery inventory drift")
    for key, original in ownership["copies"].items():
        copy = graph["copies"][key]
        require(copy["address"] == original["address"] and (copy["owner"] or "isolated") == original["reopened"],
                "Reassigned historical mail")
    for owner, limit in graph["limits"].items():
        visible = sorted(k for k, v in graph["copies"].items() if v["owner"] == owner)
        require(visible == sorted(graph["visible"][owner]) and len(visible) == 3
                and graph["remaining"][owner] == limit - len(visible), "Mailbox inventory drift")
    require(set(restore["blocked_controls"]) == {"missing_control", "missing_key_source", "lost_permissions",
                                               "attachment_drift", "mixed_checkpoint"} and len(restore["alerts"]) == 7
            and all(a["mock"] and a["owner_ref"] == row["stop_owner_ref"] for a in restore["alerts"]),
            "Missing stop evidence")
    delta, clock = restore["rollback"], restore["timing"]
    require(delta["delta_copies"] == delta["delta_attempts"] == 1 and delta["automatic_resends"] == 0
            and delta["outcome"] == "unknown" and delta["disposition"] == "copy_preserved_offline"
            and delta["reconciled"] is True and delta["root_ref"] == row["rollback_ref"]
            and all(delta[k] is False for k in ("imported", "previous_version_accepted", "standalone_uses_multiuser")),
            "Unresolved rollback delta")
    require(clock["clock"] == "simulated" and clock["rpo_basis"] == "base_plus_preserved_delta"
            and clock["incident_seconds"] == delta["captured_seconds"]
            and clock["base_only_gap_seconds"] == clock["incident_seconds"] - clock["base_seconds"] == 60
            and clock["rpo_seconds"] == row["rpo_seconds"] == clock["rpo_target_seconds"] == 0
            and clock["rto_seconds"] == clock["accepted_seconds"] - clock["incident_seconds"] == 720
            and clock["rto_seconds"] <= row["rto_seconds"] == clock["rto_target_seconds"]
            and 720 <= clock["freeze_seconds"] == 960 <= clock["window_seconds"] == 1800,
            "Recovery objective not demonstrated")


def assemble(data, identity, batch, initial, restore, root):
    require_mock(data)
    scope, decision = identity["scope"], identity["decision"]
    require(identity["task"] == "T02.3" and identity["default_mode"] == "standalone"
            and all(r["kind"] == "mock" and r["inventory_sha256"] == FIXTURE_SHA256
                    and r["public_gate"] == "keep_closed" and r["target_tested"] is False
                    and r["release_approved"] is False
                    and all(r[k] == data["common"][k] for k in ("config_ref", "environment_ref", "run_ref"))
                    for r in (identity, scope)), "Identity report mismatch")
    require(decision["target"] == "not_signed" and decision["human_signatures"] == []
            and decision["simulation"] == "rehearsal_passed" and scope["approved_policies"] == []
            and scope["inventory_sha256"] == FIXTURE_SHA256 and scope["release_approved"] is False
            and scope["configured_policy"] == identity["ownership"]["policy"] == "explicit-history"
            and scope["target_tested"] is False and scope["public_gate"] == "keep_closed",
            "Identity scope drift")
    delivery = delivery_review.review(data, batch)
    pair = freeze(data, initial["T17.1"]["artifacts"])
    verify_restore(data, identity, batch, initial, restore)
    refs = references(root)
    review = dict(task="T17.4", kind="mock", references=refs, human_review=False,
                  evidence_sha256={key: digest(value) for key, value in
                                   (("T02.3", identity), ("T16.2–T16.3", batch), ("T16.4", delivery),
                                    ("T17.2", pair), ("T17.3", restore))})
    decision = dict(task="T17.5", kind="mock", decision="keep_public_gate_closed", pilot_approved=False,
                    public_release_approved=False, human_signatures=[], approved_policies=[],
                    target={key: "not_signed" for key in refs["pending"]},
                    stop_on=["identity_or_ownership_drift", "unresolved_delivery", "external_delivery",
                             "artifact_or_config_drift", "restore_mismatch", "recovery_objective_missed"],
                    stop_owner_ref=data["T17.0"]["stop_owner_ref"])
    return dict(kind="mock", inventory_sha256=FIXTURE_SHA256, run_ref=data["common"]["run_ref"],
                environment_ref=data["common"]["environment_ref"], public_gate="keep_closed",
                simulation="rehearsal_passed", target_tested=False, release_approved=False, published=False,
                tasks={"T16.4": delivery, "T17.2": pair, "T17.3": restore, "T17.4": review, "T17.5": decision})


def run():
    data = check.read(check.HERE / "mock.json")
    require_mock(data)
    return assemble(data, signoff.run(), dispatch.run(), rehearse.run()["tasks"],
                    restore_mock.run(data), check.HERE.parents[2])


if __name__ == "__main__":
    sys.exit(dispatch.cli(sys.argv[1:], run))
