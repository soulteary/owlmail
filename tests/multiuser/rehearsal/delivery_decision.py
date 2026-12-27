"""T16.4. Reconcile this run's native path before rehearsing a future-only withdrawal."""
import context19
import check
import delivery_roles
import faults
from lab import require
from rehearsal_common import FIXTURE_SHA256, require_mock
import review_decision
from signoff import _digest
import withdrawal


# Canonical Batch 23 offline output. Rebuild the loopback projection from this
# model and the current receiver instead of accepting an extra set of fixtures.
OFFLINE = "4ba7729d39ea52a639631fc5d95b2711430ff899ebf92d5549b05d11d4501d72"
LOCAL_IDENTITY = "73f7119c75519759aa5acea247ec89b0b850154d41dd1135bb177fbd1d497f29"
BROWSER = "2cd3948d68e7b51f0d825553ed33e69eb7c8661f2aa0e42224e46e7fd1b14520"


def _pins():
    versions = check.read(context19.REPO / "examples/multiuser/u0/versions.json")
    baseline = check.read(check.HERE / "sim-01.v0.16.0.json")
    require(_digest(versions) == "ae8a0f1f2795d7cd1afdbb63da35b3c5692b819f5bda8c71f94a678d26907421"
            and versions == baseline["references"]["historical_pins"], "Recheck SIM-U0 versions")
    # The CI and volume exercises have no checkout of either upstream.
    return {k: versions[k] for k in ("gorge", "phorge")}


def _receiver(expected, local, sources):
    observed = local["receiver"]
    results = observed["connect_results"]
    require(type(results) is list and len(results) == 2
            and all(x in ("connect_refused", "connect_timeout") for x in results),
            "Missing pre-SMTP fault observations")
    faults._check_attempts(local, expected, observed["checkpoints"])
    evidence = faults._evidence(local["transport"], observed["receipts"])
    require(_digest(evidence) == expected["review"]["evidence_sha256"], "Receiver evidence changed")
    transport = {key: dict(row, mode="offline" if key == "SIM-F13" else "loopback")
                 for key, row in expected["transport"].items()}
    receipts = {row["delivery_id"]: dict(copy_id=row["copy_ids"][0], body_sha256=row["body_sha256"],
                                          ics_sha256=row["ics_sha256"])
                for row in transport.values() if row["copies"]}
    receiver = dict(connect_results=results, receipts=receipts, checkpoints=observed["checkpoints"],
                    smtp_only_status=401, fresh_store=True, stopped_store_matches=True, restart_matches=True,
                    temporary_data_removed=True, control_connected=False)
    require(_digest(local) == _digest(dict(expected, source="loopback", sources=sources,
                                           transport=transport, receiver=receiver)),
            "Delivery evidence differs between offline and loopback")


def _local_context(identity, settings):
    # The program is platform-specific and is checked separately against the pinned pair.
    common = dict(identity, review_sha256=None, sources=dict(identity["sources"], program=None))
    require(_digest(common) == LOCAL_IDENTITY
            and _digest(settings) == _digest(identity["authorities"]["proxy"]["downstream"]),
            "Changed identity controls or loopback profile")


def _inputs(data, offline, joint):
    expected = offline["T16.3"]
    require(_digest(expected) == OFFLINE and expected["sources"] == faults._inputs(data, offline),
            "Recheck T16.3 offline evidence")
    tasks = offline if joint is None else joint
    mode = "offline" if joint is None else "loopback"
    identity = tasks["T02.3"]
    stages = review_decision._sources(tasks, mode)
    require(all(identity["sources"][key] == value for key, value in stages.items()),
            "Different identity review or program")
    if joint is not None:
        _local_context(identity, joint["settings_check"])
        sources = faults._inputs(data, offline, joint)
        browser = joint["T16.2"]["browser"]
        require(browser is None or _digest(browser) == BROWSER, "Different browser observations")
        _receiver(expected, joint["T16.3"], sources)
    return dict(source=mode, program=stages["program"], historical_pins=_pins(),
                reference_sha256=delivery_roles.REFERENCE_SHA256, config_sha256=_digest(data["T16.0"]),
                stages={k: _digest(tasks[k]) for k in ("T02.3", "T16.1", "T16.2", "T16.3")})


def _summary(reference, tasks):
    series = tasks["T16.2"]["calendar"]
    review = tasks["T16.3"]["review"]
    main = review["main"]
    notes = {row["delivery_id"]: row for row in main["dispositions"].values()}
    require(series["policy"] == "explicit-history" and len(series["receipts"]) == 8
            and main["outcomes"] == reference["fault_outcomes"] and not any(main["differences"].values())
            and notes == reference["dispositions"] and review["control"]["blocked"] is True
            and review["control"]["delivery_id"] == reference["quarantined_control"],
            "Delivery decisions do not match SIM-01")
    # The historical review included a second policy. Count only this series.
    return dict(policy=series["policy"], business=series["counts"], fault_cases=main["cases"],
                fault_attempts=main["attempts"], fault_copies=main["copies"], outcomes=main["outcomes"],
                differences=main["differences"], dispositions=notes, isolated=reference["quarantined_control"])


def review(data, reference, offline, joint=None):
    require_mock(data)
    require(_digest(reference) == delivery_roles.REFERENCE_SHA256, "Recheck historical delivery decision")
    tasks = offline if joint is None else joint
    sources = _inputs(data, offline, joint)
    summary = _summary(reference, tasks)
    drill = withdrawal.rehearse(tasks["T16.3"], reference["withdrawal"])
    require(_digest(drill["withdrawal"]) == _digest(reference["withdrawal"])
            and drill["control"]["delivery_id"] == summary["isolated"]
            and drill["control"]["blocked"] is True and drill["control"]["switched"] is False,
            "Unresolved control or withdrawal changed")
    if joint is not None:
        # Rebuild the offline evidence from this run. A newly calculated outer
        # checksum must not hide a changed operator record or a different drill.
        packet = _packet(data, reference, _inputs(data, offline, None), summary, drill)
        _verify_prior(data, reference, packet, offline["T16.4"])
    packet = _packet(data, reference, sources, summary, drill)
    evidence = _digest(packet)
    roles = delivery_roles.rehearse(data, reference, evidence)
    delivery_roles.verify(data, reference, evidence, roles)
    result = dict(packet, evidence_sha256=evidence, roles=roles)
    return dict(result, review_sha256=_digest(result))


def _verify_prior(data, reference, packet, prior):
    evidence = _digest(packet)
    delivery_roles.verify(data, reference, evidence, prior["roles"])
    result = dict(packet, evidence_sha256=evidence, roles=prior["roles"])
    require(_digest(prior) == _digest(dict(result, review_sha256=_digest(result))),
            "Different offline delivery decision")


def _packet(data, reference, sources, summary, drill):
    common = data["common"]
    return dict(kind="mock", task="T16.4", source=sources["source"], sources=sources, summary=summary, drill=drill,
                inventory_sha256=FIXTURE_SHA256, environment_ref=common["environment_ref"], run_ref=common["run_ref"],
                config_ref=common["config_ref"], mode=reference["mode"], versions_ref=reference["versions_ref"],
                target_source_verified=False, target_tested=False, live_switch=False, pilot_approved=False,
                release_approved=False, public_gate="keep_closed", target="not_signed", human_signatures=[])
