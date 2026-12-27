#!/usr/bin/env python3
"""T17.4. Independently re-read two full SIM-01 reports and the fixed archival anchors."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import context19
import check
import cross_review as qa
import delivery_review
import freeze
from lab import require
from rehearsal_common import FIXTURE_SHA256
import signoff
from signoff import _digest


MANIFEST = "dcf416b65b9ed2a63105abc9acd88e87a7bdd8f34b24cc49562d5c94591af688"
PREVIOUS = "414db498895761ba794709c02a7bd698a349b9ec8b76d783c63d72db3712e278"
PLATFORMS = ("darwin/arm64", "linux/arm64")
OPTIONS = ("--manifest", "--previous", "--darwin", "--linux")


def _read(path, pin=None):
    raw = path.read_bytes()
    if pin is not None:
        require(sha256(raw).hexdigest() == pin, "Wrong archival input")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=check.unique_keys)
    json.dumps(value, allow_nan=False)
    return value


def _history(data, manifest, prior):
    require(manifest["task"] == "T17.2" and prior["batch"] == 26 and prior["focus"] == "T17.3"
            and prior["real_signoffs"] == 0 and prior["signoff_gates"] == 3, "Wrong predecessor")
    for row in (manifest, prior):
        require(row["kind"] == "mock" and row["inventory_sha256"] == FIXTURE_SHA256
                and row["run_ref"] == data["common"]["run_ref"]
                and row["environment_ref"] == data["common"]["environment_ref"]
                and row["public_gate"] == "keep_closed"
                and all(row[k] is False for k in ("release_approved", "pilot_approved", "published", "target_tested")),
                "Different rehearsal boundary")
    source = prior["source"]
    previous = prior["checks"]["cold_recovery"]
    require(previous["prior_manifest_sha256"] == MANIFEST
            and previous["prior_freeze_sha256"] == manifest["records_sha256"]
            and manifest["config_ref"] == data["common"]["config_ref"]
            and manifest["lab_profile"] == freeze.profile()
            and source["previous_default_tree"] == manifest["source"]["default_tree"]
            and source["hashes"]["OwlMail-Batch26-P04-Review-Only.patch"] == manifest["source"]["overlay_sha256"]
            and source["tag_commit"] == manifest["source"]["tag_commit"], "Changed source or release chain")
    tasks = prior["tasks"]
    qa._links(data, {k: v["offline"] for k, v in tasks.items()}, "offline")
    for key, row in tasks.items():
        require(key in qa.BASE and set(row["loopback"]) == set(PLATFORMS)
                and row["approved"] is row["target_tested"] is False, "Incomplete previous evidence")
    image = manifest["native_image"]["oci"]
    require(image["local_layout"] is True and image["registry_tested"] is False
            and image["platform"] == PLATFORMS[1] and image["binary_sha256"] ==
            manifest["cli"][PLATFORMS[1]]["programs"]["candidate"]["sha256"], "Wrong archived image")


def _bind(data, platform, joint, manifest, prior):
    earlier = {k: v["loopback"][platform] for k, v in prior["tasks"].items()}
    hashes = {k: qa._stage(data, earlier, k, "loopback") for k in qa.BASE}
    qa._freeze(earlier, hashes)
    qa._recovery(data, earlier, hashes)
    program = joint["T17.2"]["observed_program"]
    pair = {k: v["sha256"] for k, v in manifest["cli"][platform]["programs"].items()}
    require(program == earlier["T17.2"]["observed_program"] and program["sha256"] == pair == joint["sha256"]
            and program["platform"] == platform and program["profile_sha256"] == manifest["config_profile_sha256"]
            and program["browser_checked"] is (platform == PLATFORMS[0]), "Different program, profile or coverage")
    # Physical bytes, clock readings and the two pre-SMTP observations may vary.
    before, current = earlier["T17.3"]["lab"], joint["T17.3"]["lab"]
    require(set(current) == set(before) and set(current["backup"]) == set(before["backup"])
            and set(current["measurement"]) == set(before["measurement"])
            and earlier["T17.3"]["record_sha256"] == prior["checks"]["cold_recovery"]["records_sha256"][platform]
            and earlier["T17.3"]["record_sha256"] != joint["T17.3"]["record_sha256"]
            and earlier["T17.2"]["record_sha256"] != joint["T17.2"]["record_sha256"]
            and before["backup"]["archive_sha256"] != current["backup"]["archive_sha256"],
            "Missing fresh observations")
    for key in ("inventory", "checkpoint", "recovery", "rollback", "controls", "program"):
        require(_digest(before[key]) == _digest(current[key]), "Recovery facts changed")
    size = current["delta"]["preserved_bytes"]
    require(type(size) is int and size > 0 and _digest(current["delta"]) ==
            _digest(dict(before["delta"], preserved_bytes=size)), "Delta disposition changed")
    require(all(_digest(earlier[k]) == _digest(joint[k]) for k in ("T02.1", "T02.2", "T02.3", "T16.1", "T16.2")),
            "Changed identity or notification baseline")


def _run(data, report, platform, refs):
    offline, joint = report["offline"], report["loopback"]
    expected = dict(schema_version=1, kind="mock", inventory_sha256=FIXTURE_SHA256,
                    run_ref=data["common"]["run_ref"], environment_ref=data["common"]["environment_ref"],
                    public_gate="keep_closed", target_tested=False, release_approved=False, pilot_approved=False,
                    claim_policy=data["T02.0"]["claim_policy"])
    require(_digest({k: v for k, v in report.items() if k not in ("offline", "loopback")}) == _digest(expected)
            and joint["platform"] == platform, "Wrong platform or scope")
    if platform == PLATFORMS[1]:
        require(joint["uid"] == joint["gid"] == 1000, "Expected the isolated volume profile")
    # Older T17.4 reports are still valid. Never silently strip a downstream decision.
    if "T17.5" in offline or "T17.5" in joint:
        import maintainer
        maintainer.verify(data, offline, **refs)
        maintainer.verify(data, offline, joint, **refs)
    else:
        for group in (offline, joint):
            actual = qa.review(data, offline, None if group is offline else joint, **refs)
            require(_digest(group["T17.4"]) == _digest(actual), "Stale QA observation")
    return joint["T17.4"]


def _compare(left, right):
    # Never compare platform-dependent binary IDs, clock readings or backup hashes for equality.
    for section, fields in (("identity", ("roles", "subjects", "directory_ref", "domain_ref", "policy", "routes",
                                          "owners", "isolated", "visible", "notification_receipts")),
                            ("delivery", ("queue_ref", "consumer_ref", "smtp_target_ref", "delivery_ref",
                                          "projection_revision", "unknown_dispositions", "isolated_control",
                                          "delta_owner_ref", "storage_owner_ref", "user_missing")),
                            ("recovery", ("historical", "measured", "controls", "missing"))):
        require(all(_digest(left[section][key]) == _digest(right[section][key]) for key in fields),
                "Different cross-platform facts")


def assemble(manifest, previous, darwin, linux):
    return check_reports(manifest, previous, [_read(darwin), _read(linux)])


def check_reports(manifest, previous, reports):
    """Use the same parsed observations for T17.4 and T17.5."""
    require(len(reports) == len(PLATFORMS), "Expected two lab reports")
    data = context19.load()
    archive = _read(manifest, MANIFEST)
    prior = _read(previous, PREVIOUS)
    _history(data, archive, prior)
    refs = dict(identity_reference=signoff.run(), delivery_reference=delivery_review.run())
    require(_digest(reports[0]["offline"]) == _digest(reports[1]["offline"]), "Different offline models")
    reviews = {}
    for platform, report in zip(PLATFORMS, reports):
        reviews[platform] = _run(data, report, platform, refs)
        _bind(data, platform, report["loopback"], archive, prior)
    _compare(*reviews.values())
    row = dict(task="T17.4", batch=27, kind="mock", inventory_sha256=FIXTURE_SHA256,
               environment_ref=data["common"]["environment_ref"], run_ref=data["common"]["run_ref"],
               config_ref=data["common"]["config_ref"], reviewer_ref=data["common"]["reviewer_ref"],
               historical_manifest_sha256=MANIFEST, previous_report_sha256=PREVIOUS,
               offline_review_sha256=reports[0]["offline"]["T17.4"]["review_sha256"],
               platform_reviews={k: v["review_sha256"] for k, v in reviews.items()},
               current_sources={k: v["evidence_sha256"] for k, v in reviews.items()},
               historical_image_only=True, distinct_recovery_records=True, simulation="consistent",
               target="not_signed", target_rechecks=qa.RECHECK, human_signatures=[], human_review=False,
               user_missing=1, unresolved_control_isolated=True, import_approved=False, resend_approved=False,
               target_tested=False, candidate_approved=False, pilot_approved=False, release_approved=False,
               deployment_approved=False, published=False, service_resumed=False, public_gate="keep_closed")
    return dict(row, packet_sha256=_digest(row))


def main(args):
    if len(args) != 8 or set(args[::2]) != set(OPTIONS) or any(not s or s.startswith("--") for s in args[1::2]):
        print("Usage: qa_packet.py --manifest FILE --previous FILE --darwin FILE --linux FILE", file=sys.stderr)
        return 2
    try:
        paths = {key[2:]: Path(value) for key, value in zip(args[::2], args[1::2])}
        result = assemble(**paths)
    except qa.ReturnTo as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception:
        print("SIM-01 QA packet rejected. Check the two archives and both local reports.", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
