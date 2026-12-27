"""T17.5. Route changes and incidents to rechecks. No operational controls."""
import context19
import delivery_roles
from rehearsal_common import require_mock
import release_review
import scope_review
from signoff import _digest


# Parsed tasks["T17.5"] from the original SIM-01 review, before this rehearsal.
HISTORICAL_SHA256 = "765d83601a7ac281043adbfbe3bb978c5d6a163f20f6e6f60ee98c0a23d08f35"
DUTY_SHA256 = "4e5f4c7b84239690add4bcc498482af90536ae35197b7a215081d11eb1eb8210"
INCIDENTS = {
    "identity_or_ownership_drift": ("identity",),
    "unresolved_delivery": ("delivery",),
    "external_delivery": ("identity", "delivery"),
    "artifact_or_config_drift": ("candidate",),
    "restore_mismatch": ("identity", "delivery", "storage"),
    "recovery_objective_missed": ("storage",),
}
# Translate actual T16.4 duty labels to the six historical stop conditions.
ALERTS = {
    "cross_mailbox": "identity_or_ownership_drift", "unauthorized_recipient": "identity_or_ownership_drift",
    "unexpected_egress": "external_delivery", "unexplained_loss": "unresolved_delivery",
    "duplicate": "unresolved_delivery", "unexpected_resend": "unresolved_delivery",
    "unresolved_delivery": "unresolved_delivery", "inconsistent_recovery": "restore_mismatch",
}
# The added deployment triggers use the corresponding established retest scope.
ALSO = {"domain": "scope", "scheduler": "queue", "writeback": "ledger", "delivery_target": "routing",
        "configuration": "build_flags", "target_scale": "volume"}
GROUPS = {
    "identity": (("pause_new_bindings", "compare_prior_ownership"), ("T02.2", "T02.3")),
    "delivery": (("pause_creation_and_claims", "reconcile_unknown_and_pending"), ("T16.3", "T16.4")),
    "candidate": (("stop_promotion", "keep_old_manifest", "pin_new_manifest"), ("T17.2",)),
    "storage": (("hold_writes", "recover_separately", "remeasure_at_target_scale"), ("T17.3",)),
}
STOP = ("stop_expansion", "close_affected_ingress", "pause_creation_and_claims", "hold_writes",
        "preserve_scene_ledger_and_deltas")


def _check(ok):
    if not ok:
        raise ValueError("Invalid SIM-01 stop or recheck")


def _groups():
    # The pinned namespace rule overlaps the first identity rule.
    identity, ownership, delivery, storage, candidate = scope_review._archived_rules()
    _check(set(ownership[0]) <= set(identity[0]))
    groups = dict(identity=identity[0], delivery=delivery[0], candidate=candidate[0], storage=storage[0])
    _check(len(set().union(*groups.values())) == 24)
    return {k: list(v) + [name for name, prior in ALSO.items() if prior in v] for k, v in groups.items()}


def route(events):
    """Collect all matching scopes. Incidents take priority over planned changes."""
    _check(type(events) is list and events and all(type(name) is str for name in events))
    groups = _groups()
    observed = set(events)
    _check(observed <= set(INCIDENTS).union(ALERTS, *groups.values()))
    alarms = {ALERTS.get(name, name) for name in observed} & set(INCIDENTS)
    affected = {group for alarm in alarms for group in INCIDENTS[alarm]}
    changes = [ALSO.get(name, name) for key, names in groups.items() for name in names
               if key in affected or name in observed]
    selected = [key for key, names in groups.items() if key in affected or observed.intersection(names)]
    actions = list(STOP) if alarms else ["stop_expansion"]
    tasks = []
    for key in selected:
        actions.extend(GROUPS[key][0])
        tasks.extend(GROUPS[key][1])
    return dict(incidents=[key for key in INCIDENTS if key in alarms], areas=selected,
                actions=list(dict.fromkeys(actions)), retest=scope_review.retest_for(changes),
                return_to=tasks + ["T17.4", "T17.5"])


def after_stop(action, *, rechecked):
    """A completed recheck allows handoff for review only. No mail or switch is executed."""
    _check(type(rechecked) is bool and type(action) is str)
    if action == "submit_for_review":
        return "await_independent_review" if rechecked else "await_retest"
    if action == "standalone_original_data":
        return "separate_standalone_scope"
    _check(action in ("standalone_multiuser_data", "resend_unknown", "resume", "expand", "publish"))
    return "blocked"


def rehearse(data):
    require_mock(data)
    cfg = data["T16.0"]
    duty = delivery_roles._duty(data, dict(queue_lease_projection=cfg["delivery_owner_ref"],
                                          copies_and_unknown=cfg["reconciliation_owner_ref"], business="SIM-Business"))
    refs = release_review.references(context19.REPO)
    historical = dict(task="T17.5", kind="mock", decision="keep_public_gate_closed", pilot_approved=False,
                      public_release_approved=False, human_signatures=[], approved_policies=[],
                      target=dict.fromkeys(refs["pending"], "not_signed"), stop_on=list(INCIDENTS),
                      stop_owner_ref=duty["stop_owner_ref"])
    _check(_digest(historical) == HISTORICAL_SHA256 and duty["automatic_resume"] is False
           and duty["stop_on"] == list(ALERTS) and _digest(duty) == DUTY_SHA256)
    groups = _groups()
    changes = {key: dict(triggers=names, **route(names)) for key, names in groups.items()}
    incidents = {name: route([name]) for name in INCIDENTS}
    mixed = route(["namespace", "writeback", "binary", "target_scale", "unexpected_egress"])
    _check(mixed["areas"] == list(GROUPS) and mixed["actions"][:len(STOP)] == list(STOP))
    guards = {key: after_stop(key, rechecked=True) for key in
              ("standalone_multiuser_data", "resend_unknown", "resume", "expand", "publish")}
    _check(set(guards.values()) == {"blocked"})
    return dict(historical_sha256=HISTORICAL_SHA256, duty_sha256=DUTY_SHA256,
                stop_owner_ref=duty["stop_owner_ref"],
                pause_owner_ref=duty["pause_creation_and_claims"],
                reconciliation_owner_ref=duty["preserve_ledger_and_check_receipts"],
                stop_on=list(INCIDENTS), duty_alerts=dict(ALERTS), changes=changes, incidents=incidents,
                mixed=mixed, safeguards=guards, resume_requires=duty["resume_requires"],
                after_retest=after_stop("submit_for_review", rechecked=True),
                standalone_fallback=after_stop("standalone_original_data", rechecked=True),
                automatic_resume=False, automatic_resends=0, service_resumed=False, public_gate="keep_closed")
