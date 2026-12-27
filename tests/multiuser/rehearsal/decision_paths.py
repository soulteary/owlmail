"""T17.5. Check hypothetical written decisions, never issue any permission."""

import context19
from lab import Failure, require
from rehearsal_common import require_mock
from signoff import _digest


# Each path is a sequence of requirements, not a log of actions performed.
PILOT = ("independent_review", "candidate_review", "written_choice", "pilot_scope",
         "pilot_deployment", "login_check", "business_delivery", "a01_completion")
PUBLIC = PILOT + ("distribution_record", "release_verification", "deployment_record",
                  "pair_check", "group_check", "scope_check")
PATHS = {"keep_closed": ("written_choice",), "limited_pilot": PILOT, "public_open": PUBLIC}
SCENARIOS = {
    "keep_closed": ("keep_closed", "written_choice"),
    "candidate_only": ("limited_pilot", "candidate_review"),
    "pilot_choice": ("limited_pilot", "written_choice"),
    "pilot_only": ("limited_pilot", "a01_completion"),
    "public_choice": ("public_open", "written_choice"),
    "a01_complete": ("public_open", "a01_completion"),
    "distribution_only": ("public_open", "distribution_record"),
    "deployment_only": ("public_open", "deployment_record"),
    "scoped_rollout": ("public_open", "scope_check"),
}


def _bindings(data):
    cfg, identity = data["common"], data["T02.0"]
    roles = dict(qa=cfg["reviewer_ref"], maintainer="SIM-Maintainer",
                 release=data["T17.0"]["release_owner_ref"], deployment="SIM-Deploy")
    require(len(set(roles.values())) == len(roles), "Separate hypothetical decision roles required")
    # No lab executable, tag, signature or actual target is represented by these symbols.
    scope = dict(environment_ref=cfg["environment_ref"], run_ref=cfg["run_ref"], config_ref=cfg["config_ref"],
                 project_ref="SIM-Pilot-Project", domain_ref=identity["domain_ref"], policy=identity["claim_policy"],
                 participants=[identity["participant_a_ref"], identity["participant_b_ref"]],
                 group_ref="SIM-Group", final_scope_ref="SIM-Bounded-Scope", artifact_ref="SIM-Hypothetical-Artifact")
    return roles, scope


def _requirements(data, choice):
    roles, scope = _bindings(data)
    pair = scope["participants"]
    expansion = ["login", "delivery", "backlog", "quota", "alerts"]
    specs = {
        "independent_review": ("qa", ["T02", "T16", "T17", "no_open_blockers"]),
        "candidate_review": ("maintainer", ["exact_candidate"]),
        "written_choice": ("maintainer", [choice]),
        "pilot_scope": ("maintainer", pair),
        "pilot_deployment": ("deployment", pair),
        "login_check": ("qa", pair),
        "business_delivery": ("deployment", pair),
        "a01_completion": ("qa", ["business_cycle", "address_change", "capacity_alerts", "job_takeover",
                                  "health_probes", "recovery", "withdrawal", "no_open_blockers"]),
        "distribution_record": ("release", ["public_distribution"]),
        "release_verification": ("qa", ["release_page", "signature", "checksums", "manifest", "provenance",
                                       "image_aliases", "download", "standalone_upgrade_rollback"]),
        "deployment_record": ("deployment", [*pair, scope["group_ref"], scope["final_scope_ref"]]),
        "pair_check": ("qa", [*pair, *expansion]),
        "group_check": ("qa", [scope["group_ref"], *expansion]),
        "scope_check": ("qa", [scope["final_scope_ref"], *expansion]),
    }
    require(choice in PATHS, "Unknown hypothetical choice")
    branch = _digest(dict(choice=choice, scope=scope))
    return [dict(step=step, role_ref=roles[specs[step][0]], requires=list(specs[step][1]),
                 hypothetical=True, branch_sha256=branch) for step in PATHS[choice]]


def _check(data, choice, records):
    """Only an exact prefix is meaningful. Even a complete prefix grants no rights."""
    expected = _requirements(data, choice)
    require(type(records) is list and 0 < len(records) <= len(expected)
            and _digest(records) == _digest(expected[:len(records)]), "Invalid hypothetical sequence")
    return dict(hypothetical=True, choice=choice, hypothetical_steps=[r["step"] for r in records],
                would_require_next=expected[len(records)]["step"] if len(records) < len(expected) else None,
                requirements_sha256=_digest(records))


def _controls(data, paths):
    public, pilot = paths["public_open"], paths["limited_pilot"]

    def omit(rows, step):
        return [row for row in rows if row["step"] != step]

    def change(rows, step, **values):
        return [dict(row, **values) if row["step"] == step else row for row in rows]

    entries = {row["step"]: row for row in public}
    swapped = list(pilot)
    login, delivery = PILOT.index("login_check"), PILOT.index("business_delivery")
    swapped[login], swapped[delivery] = swapped[delivery], swapped[login]
    cases = {
        "closed_to_pilot": ("keep_closed", paths["keep_closed"] + [entries["pilot_scope"]]),
        "pilot_to_distribution": ("limited_pilot", pilot + [entries["distribution_record"]]),
        "relabel_pilot": ("public_open", pilot),
        "missing_qa": ("public_open", omit(public, "independent_review")),
        "missing_candidate": ("public_open", omit(public, "candidate_review")),
        "missing_choice": ("public_open", omit(public, "written_choice")),
        "missing_pilot_record": ("limited_pilot", omit(pilot, "pilot_scope")),
        "no_pilot_deployment": ("limited_pilot", omit(pilot, "pilot_deployment")),
        "delivery_before_login": ("limited_pilot", swapped),
        "release_before_a01": ("public_open", omit(public, "a01_completion")),
        "missing_distribution": ("public_open", omit(public, "distribution_record")),
        "unverified_release": ("public_open", omit(public, "release_verification")),
        "missing_deployment": ("public_open", omit(public, "deployment_record")),
        "skipped_group": ("public_open", omit(public, "group_check")),
        "wider_pilot": ("limited_pilot", change(pilot, "pilot_scope", requires=["SIM-Domain"])),
        "release_as_deployer": ("public_open", change(public, "deployment_record",
                                                        role_ref=entries["distribution_record"]["role_ref"])),
    }
    blocked = []
    for name, (choice, rows) in cases.items():
        try:
            _check(data, choice, rows)
        except Failure:
            blocked.append(name)
        else:
            raise Failure("Unexpected hypothetical progression")
    return blocked


def rehearse(data):
    require_mock(data)
    roles, scope = _bindings(data)
    paths = {choice: _requirements(data, choice) for choice in PATHS}
    scenarios = {}
    for name, (choice, last) in SCENARIOS.items():
        prefix = paths[choice][:PATHS[choice].index(last) + 1]
        scenarios[name] = _check(data, choice, prefix)
    return dict(task="T17.5", kind="mock", hypothetical=True, choices={k: list(v) for k, v in PATHS.items()},
                scope=scope, roles=roles, scenarios=scenarios, hypothetical_requirements=paths,
                blocked_controls=_controls(data, paths), human_signatures=[], target_tested=False,
                candidate_approved=False, release_approved=False, deployment_approved=False,
                pilot_approved=False, published=False, public_gate="keep_closed")
