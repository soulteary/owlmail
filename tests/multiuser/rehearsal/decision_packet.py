#!/usr/bin/env python3
"""T17.5. Bind the simulated written decision to archived QA and both new observations."""
import json
from pathlib import Path
import sys

import context19
import cross_review as qa
from lab import require
import maintainer
import qa_packet
from signoff import _digest


PACKET = "e940d65934c5e5bc2b5e624d58058380aa2814159d410cc6615576747538ef10"
REPORT = "58f4300327a5056b18006c33ef0fc52981607d285e3bf5cdf856705f67d21e49"
OPTIONS = (*qa_packet.OPTIONS, "--packet", "--report")


def _archived(packet, report):
    summary = report["checks"]["cross_review"]
    require(packet["packet_sha256"] == _digest({k: v for k, v in packet.items() if k != "packet_sha256"})
            == summary["packet_sha256"] and summary["packet_file_sha256"] == PACKET
            and packet["batch"] == report["batch"] == 27 and packet["task"] == report["focus"] == "T17.4"
            and packet["historical_manifest_sha256"] == qa_packet.MANIFEST
            and packet["previous_report_sha256"] == qa_packet.PREVIOUS
            and packet["target"] == "not_signed" and packet["human_review"] is False
            and report["real_signoffs"] == 0 and packet["user_missing"] == 1
            and packet["unresolved_control_isolated"] is True, "Different historical review")
    qa._closed(packet)
    reviews = dict(packet["platform_reviews"], offline=packet["offline_review_sha256"])
    require(reviews == summary["current_reviews_sha256"] and set(reviews) == {"offline", *qa_packet.PLATFORMS},
            "Missing archived role checks")
    for env, checksum in reviews.items():
        tasks = {k: v["offline"] if env == "offline" else v["loopback"][env] for k, v in report["tasks"].items()}
        review = tasks["T17.4"]
        require(checksum == review["review_sha256"] == _digest({k: v for k, v in review.items()
                                                                 if k != "review_sha256"})
                and review["sources"] == {k: _digest(tasks[k]) for k in qa.BASE}
                and review["evidence_sha256"] == _digest(review["sources"]), "Wrong archived evidence")
        if env != "offline":
            require(packet["current_sources"][env] == review["evidence_sha256"], "Different archived platform")


def _fresh(old, current):
    for key in ("T17.2", "T17.3"):
        require(old[key]["record_sha256"] != current[key]["record_sha256"], "Reused lab record")
    for key in ("archive_sha256", "manifest_sha256"):
        require(old["T17.3"]["lab"]["backup"][key] != current["T17.3"]["lab"]["backup"][key],
                "Reused cold backup")
    require(old["T17.2"]["observed_program"] == current["T17.2"]["observed_program"]
            and old["T17.4"]["review_sha256"] != current["T17.4"]["review_sha256"],
            "Different program or stale review")


def _common(record):
    written = record["written"]
    scopes = written["authorization_records"]
    require(written["choice"] == "keep_closed" and set(scopes) == set(maintainer.OWNERS)
            and written["approved_policies"] == [] and written["delta"]["user_missing"] == 1,
            "Wrong scope")
    purposes = {}
    for key, value in scopes.items():
        require(value["purpose"] == key and value["status"] == "not_granted" and value["scope"] == []
                and value["human_signatures"] == [] and value["review_sha256"] == record["review_sha256"]
                and value["record_sha256"] == _digest({k: v for k, v in value.items() if k != "record_sha256"}),
                "Misbound authorization")
        purposes[key] = {k: v for k, v in value.items() if k not in ("review_sha256", "record_sha256")}
    return dict(written, authorization_records=purposes)


def assemble(manifest, previous, packet, report, darwin, linux):
    historical = qa_packet._read(packet, PACKET)
    prior = qa_packet._read(report, REPORT)
    _archived(historical, prior)
    runs = [qa_packet._read(darwin), qa_packet._read(linux)]
    require(all("T17.5" in r[k] for r in runs for k in ("offline", "loopback")), "Missing local decision")
    # Rebuild QA and every T17.5 record using exactly these parsed files.
    current = qa_packet.check_reports(manifest, previous, runs)
    base = runs[0]["offline"]["T17.5"]
    common = _common(base)
    require(base["review_sha256"] == current["offline_review_sha256"] == historical["offline_review_sha256"],
            "Changed offline baseline")
    decisions = {"offline": base["decision_sha256"]}
    for platform, run in zip(qa_packet.PLATFORMS, runs):
        local = run["loopback"]
        _fresh({k: v["loopback"][platform] for k, v in prior["tasks"].items()}, local)
        item = local["T17.5"]
        require(_digest(_common(item)) == _digest(common)
                and item["review_sha256"] == current["platform_reviews"][platform]
                and item["evidence_sha256"] == current["current_sources"][platform]
                and item["platform"] == platform and item["source"] == "loopback"
                and all(_digest(item[k]) == _digest(base[k]) for k in ("hypothetical_paths", "stop")),
                "Inconsistent decision")
        decisions[platform] = item["decision_sha256"]
    row = dict(task="T17.5", batch=28, kind="mock", environment_ref=base["environment_ref"], run_ref=base["run_ref"],
               config_ref=base["config_ref"], inventory_sha256=base["inventory_sha256"],
               archived_files=dict(packet_sha256=PACKET, report_sha256=REPORT),
               archived_qa_sha256=historical["packet_sha256"], current_qa_sha256=current["packet_sha256"],
               platform_reviews=current["platform_reviews"], offline_review_sha256=current["offline_review_sha256"],
               decisions=decisions, written=common, hypothetical_paths_sha256=_digest(base["hypothetical_paths"]),
               stop_sha256=_digest(base["stop"]), simulation="rehearsal_only", default_mode="standalone",
               target="not_signed", human_review=False, human_signatures=[], target_tested=False,
               candidate_approved=False, pilot_approved=False, release_approved=False, deployment_approved=False,
               published=False, service_resumed=False, ingress_reopened=False, import_approved=False,
               resend_approved=False, public_gate="keep_closed")
    qa._closed(row)
    return dict(row, packet_sha256=_digest(row))


def main(args):
    if len(args) != 2 * len(OPTIONS) or set(args[::2]) != set(OPTIONS) or any(
            not s or s.startswith("--") for s in args[1::2]):
        print("Usage: decision_packet.py --manifest FILE --previous FILE --packet FILE --report FILE "
              "--darwin FILE --linux FILE", file=sys.stderr)
        return 2
    try:
        result = assemble(**{k[2:]: Path(v) for k, v in zip(args[::2], args[1::2])})
        output = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
    except qa.ReturnTo as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception:
        print("SIM-01 T17.5 rejected. Check the archived files and both new reports.", file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
