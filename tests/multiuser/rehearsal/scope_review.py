"""T02.3. Independent SIM-01 scope checks with no deployment approval path."""
from copy import deepcopy
from functools import lru_cache

import context19
import authority
from policy_matrix import ROUTES
from rehearsal_common import FIXTURE_SHA256, require_mock
from scope_mock import PRIMARY, COMPARISON
import signoff


# Parsed JSON of the archived SIM-01 signoff, including its five retest rules.
SIGNOFF_SHA256 = "c2410d704c4dd335e2077362c5d13208c15c0722c5223adf18a4a8bb68a7e1d0"


def _check(condition):
    if not condition:
        raise ValueError("Invalid SIM-01 scope")


def _rules(scope):
    return tuple((tuple(row["changes"]), tuple(row["retest"])) for row in scope["retest_rules"])


@lru_cache(maxsize=1)
def _archived_rules():
    # Repeated queries use the reviewed tuples. Never cache a mutable report.
    reference = signoff.run()
    _check(signoff._digest(reference) == SIGNOFF_SHA256)
    return _rules(reference["scope"])


def _targets(changes, rules):
    """An overlapping change such as namespace must collect every matching rule."""
    _check(type(changes) is list and changes and all(type(key) is str for key in changes))
    keys = set(changes)
    _check(keys <= {key for triggers, _ in rules for key in triggers})
    return list(dict.fromkeys(task for triggers, tasks in rules if keys.intersection(triggers) for task in tasks))


def retest_for(changes):
    """Resolve a nonempty list of known change names in the pinned rule order."""
    return _targets(changes, _archived_rules())


def _participants(reference, records, mode):
    expected = {}
    for subject, prior in reference["participants"].items():
        # Derive the hidden sets before and after the edit independently. Future
        # deliveries did not yet exist and cannot count as hidden messages.
        view = dict(prior["expected"])
        for stage in ("before", "after"):
            view["hidden_" + stage] = sorted(
                label for label, row in reference["ownership"]["copies"].items()
                if row[stage] not in (subject, "not_delivered"))
        expected[subject] = dict(kind="mock", task="T02.3", source=mode, subject=subject,
                                 record_ref=prior["record_ref"], channel_ref=prior["channel_ref"],
                                 run_ref=prior["run_ref"], policy=PRIMARY,
                                 original_route=ROUTES[prior["original_address"]],
                                 current_route=ROUTES[prior["current_address"]], human_confirmed=False,
                                 target_tested=False, matches=True, expected=view, observed=view)
    # Compare typed JSON so 1 and 0 cannot stand in for review booleans.
    _check(signoff._digest(records) == signoff._digest(expected))


def _authorities(data, reference, authorities, mode):
    cfg, common = data["T02.0"], data["common"]
    _check(set(authorities) == {"identity", "proxy"})
    for role, record in authorities.items():
        expected = dict(kind="mock", owner_ref=cfg[role + "_owner_ref"], evidence_mode=mode,
                        namespace=cfg["namespace_ref"], domain_ref=cfg["domain_ref"], policy=PRIMARY,
                        record_ref="SIM-" + role.capitalize() + "-Review", inventory_sha256=FIXTURE_SHA256,
                        human_confirmed=False, target_tested=False, matches=True,
                        **{key: common[key] for key in ("environment_ref", "run_ref", "config_ref")})
        if role == "identity":
            expected.update(reference["identity_source"], assertion_ttl_seconds=86400, case_count=32,
                            directory_tested=False, assertion_age_measured=False,
                            simulated_assertions_checked=mode == "loopback",
                            source_sha256=reference["source_sha256"]["T02.1"],
                            channels={k: v["channel_ref"] for k, v in reference["participants"].items()})
        else:
            proxy = reference["proxy"]
            expected.update(proxy_ref=proxy["proxy_ref"], backend_ref=proxy["backend_ref"],
                            checks=proxy["checks"], source_sha256=signoff._digest(proxy),
                            proxy_profile="offline", upstream_tested=False,
                            downstream=authority._profile_record() if mode == "loopback" else None)
        _check(signoff._digest(record) == signoff._digest(expected))


def _review(data, reference, participants, authorities):
    require_mock(data)
    _check(signoff._digest(reference) == SIGNOFF_SHA256)
    scope = reference["scope"]
    cfg = data["T02.0"]
    roles = [scope["reviewer_ref"], authorities["identity"]["owner_ref"], authorities["proxy"]["owner_ref"],
             *(r["subject"] for r in participants.values())]
    _check(len(roles) == len(set(roles)) == 5)
    mode = authorities["identity"]["evidence_mode"]
    _check(mode in ("offline", "loopback"))
    _participants(reference, participants, mode)
    _authorities(data, reference, authorities, mode)

    routes = {ROUTES[addr]: {k: row[k] for k in ("owner", "state", "revision")}
              for addr, row in reference["ownership"]["routes"].items()}
    rules = _rules(scope)
    by_change = {key: _targets([key], rules) for triggers, _ in rules for key in triggers}
    return dict(kind="mock", task="T02.3", source=mode, reviewer_ref=scope["reviewer_ref"],
                identity_owner_ref=scope["identity_owner_ref"], proxy_owner_ref=cfg["proxy_owner_ref"],
                environment_ref=scope["environment_ref"], run_ref=scope["run_ref"], config_ref=scope["config_ref"],
                inventory_sha256=FIXTURE_SHA256, subjects=list(scope["subjects"]), routes=routes,
                namespace=scope["namespace"], domain_ref=scope["domain_ref"], domain_wide=False,
                recycling_plan_ref=cfg["recycling_plan_ref"], simulated_policies=[PRIMARY],
                excluded_policies=[COMPARISON], approved_policies=[], human_signatures=[],
                assertion_ttl_seconds=authorities["identity"]["assertion_ttl_seconds"],
                validity=dict(mode="current_mock_run_only", run_ref=scope["run_ref"],
                              config_ref=scope["config_ref"], target_expires_at=None),
                retest_rules=deepcopy(scope["retest_rules"]), retest_by_change=by_change,
                target_tested=False, pilot_approved=False, release_approved=False, public_gate="keep_closed")


def review(data, reference, participants, authorities):
    """Return only the scope projection, never raw records, addresses or credentials."""
    try:
        return _review(data, reference, participants, authorities)
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        raise ValueError("Invalid SIM-01 scope review") from None
