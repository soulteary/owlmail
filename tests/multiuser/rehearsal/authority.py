"""T02.3. Verify the two synthetic owner records and separate upstream assumptions from CLI evidence."""
import context19
import check
from delivery_mock import COPY
from history_mock import A, B, NEW, ORIGINAL, OTHER
import identity
from lab import Failure, require
import proxy_mock
from rehearsal_common import FIXTURE_SHA256, require_mock
import signoff


# Include only the fixed lab identity/transport boundary in the public digest.
# No generated port, account material or certificate enters the review.
_PROFILE = {
    "mode": "multiuser", "claim-policy": "explicit-history",
    "identity-namespace": "main", "identity-trusted-proxies": "127.0.0.1/32",
    "identity-subject-header": "X-Auth-User", "identity-email-header": "X-Auth-Email",
    "identity-verified-header": "X-Auth-Email-Verified", "recipient-allowed-domains": "example.test",
    "ip": "127.0.0.1", "web-ip": "127.0.0.1", "tls": True, "smtp-auth-require-tls": True,
}
_SOURCE = ("versions_ref", "directory_ref", "assertion_expiry_ref", "notification_mapping_ref",
           "recycling_plan_ref", "stable_nonreused_id", "independent_control")


def _same(observed, expected):
    # Canonical JSON preserves the distinction between boolean, integer and float.
    require(signoff._digest(observed) == signoff._digest(expected), "SIM-01 authority evidence disagrees")


def _profile_record():
    return dict(namespace="main", domain="example.test", loopback_only=True, header_mapping_matches=True,
                profile_sha256=signoff._digest(_PROFILE))


def settings(root):
    """Check a lab configuration at creation, before recovery and after relocation."""
    cfg = check.read(root / "config/settings.json")
    observed = {k: v for k, v in cfg.items() if k in _PROFILE or k.startswith("identity-")}
    _same(observed, _PROFILE)
    headers = tuple(observed["identity-" + k + "-header"] for k in ("subject", "email", "verified"))
    require(headers == proxy_mock.HEADERS, "Unexpected lab header mapping")
    return _profile_record()


def _downstream(tasks):
    require(tasks["gated_refused"] is True and tasks["verified_email_refused"] is True,
            "Unverified lab policy boundary")
    _same(tasks["settings_check"], _profile_record())
    routes = {"SIM-Route-A": dict(owner=A, revision=2, state="bound"),
              "SIM-Route-B": dict(owner=B, revision=2, state="bound")}
    pending = {route: dict(owner=None, revision=1, state="pending") for route in routes}
    bound = dict(delivery_state="bound", history_state="retained")
    conflict = dict(delivery_state="conflict", history_state="none")
    unverified = dict(delivery_state="verification_required", history_state="none")
    states = {key: dict(unverified, visible=[COPY]) for key in ("expired", "email_changed", "email_restored")}
    states["current"] = dict(bound, visible=[COPY])
    _same(tasks["T02.1"], dict(
        kind="mock", task="T02.1", target_tested=False, before_binding=pending,
        missing_identity_status=401, missing_evidence=dict(unverified, visible=[]),
        no_email=dict(delivery_state="unbound", history_state="none", visible=[]),
        first_login={user: dict(bound, visible=[]) for user in (A, B)}, conflict=dict(conflict, visible=[]),
        routes=routes, retained=2,
        after_delivery=dict(assertions=states, same_copy=True, cross_read_status=404, routes=routes)))
    replay = tasks["T02.2"]
    require(replay["claim_policy"] == "explicit-history" and replay["verified_new_addresses_match"] is True,
            "Unexpected downstream route policy")
    _same(replay["rotation"], dict(before_verification={A: unverified, B: unverified},
                                  verified_before_edit={A: bound, B: conflict}, independent_mock_proofs=True))
    for stage in ("old_claims_blocked", "old_claims_reassigned"):
        _same(replay[stage], {A: conflict, B: conflict})
    _same(replay["current"], {A: bound, B: dict(delivery_state="bound", history_state="none")})


def _review(data, reference, tasks, live):
    require_mock(data)
    cfg, common = data["T02.0"], data["common"]
    namespace, policy = cfg["namespace_ref"], cfg["claim_policy"]
    source = {k: cfg[k] for k in _SOURCE}
    channels = {A: cfg["channel_a_ref"], B: cfg["channel_b_ref"]}
    require(len({*channels.values(), common["inbox_ref"]}) == 3
            and len({cfg["identity_owner_ref"], cfg["proxy_owner_ref"], common["reviewer_ref"], A, B}) == 5
            and cfg["stable_nonreused_id"] is True and cfg["independent_control"] is True
            and cfg["domain_ref"] == data["T16.0"]["domain_ref"], "Non-independent synthetic identities")
    _same(reference["identity_source"], source)
    scope = reference["scope"]
    require(scope["namespace"] == namespace and scope["domain_ref"] == cfg["domain_ref"]
            and scope["domain"] == "orchard.test" and scope["domain_wide"] is False
            and scope["addresses"] == [ORIGINAL, OTHER, NEW] and scope["blocked_addresses"] == [OTHER]
            and scope["identity_owner_ref"] == cfg["identity_owner_ref"]
            and scope["reviewer_ref"] == common["reviewer_ref"]
            and scope["configured_policy"] == policy == "explicit-history", "Identity scope mismatch")

    original = reference["identity"]
    _same(reference["source_sha256"], signoff.BASELINE)
    require(signoff._digest(original) == signoff.BASELINE["T02.1"], "Identity baseline changed")
    model = identity.offline(data)
    _same(model["cases"], original["cases"])
    _same(channels, model["assumed_channels"])
    proxy = proxy_mock.review(data, original)
    _same(reference["proxy"], proxy)
    _same(model["forwarding"], proxy["checks"])
    require(model["case_count"] == 32 and model["assertion_ttl_seconds"] == 86400,
            "Incomplete mock identity review")
    if live:
        _downstream(tasks)
    else:
        _same(tasks["T02.1"], model)

    shared = dict(kind="mock", namespace=namespace, policy=policy, domain_ref=cfg["domain_ref"],
                  inventory_sha256=FIXTURE_SHA256, environment_ref=common["environment_ref"],
                  run_ref=common["run_ref"], config_ref=common["config_ref"], target_tested=False,
                  human_confirmed=False, matches=True, evidence_mode="loopback" if live else "offline")
    fields = ("kind", "inventory_sha256", "environment_ref", "run_ref", "config_ref", "target_tested")
    for record in (reference, scope):
        _same({k: record[k] for k in fields}, {k: shared[k] for k in fields})
        require(record["release_approved"] is False and record["public_gate"] == "keep_closed",
                "Unexpected approval")
    return dict(
        identity=dict(**shared, **source, owner_ref=cfg["identity_owner_ref"], record_ref="SIM-Identity-Review",
                      source_sha256=signoff.BASELINE["T02.1"], channels=channels, case_count=model["case_count"],
                      assertion_ttl_seconds=model["assertion_ttl_seconds"], directory_tested=False,
                      assertion_age_measured=False, simulated_assertions_checked=live),
        proxy=dict(**shared, owner_ref=proxy["owner_ref"], record_ref="SIM-Proxy-Review",
                   proxy_ref=proxy["proxy_ref"], backend_ref=proxy["backend_ref"], checks=proxy["checks"],
                   source_sha256=signoff._digest(proxy), upstream_tested=False,
                   proxy_profile="offline", downstream=_profile_record() if live else None))


def review(data, reference, tasks, *, live=False):
    """Return only references, fixed model checks and the verified lab scope."""
    try:
        require(type(live) is bool, "Expected boolean mode")
        return _review(data, reference, tasks, live)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, Failure):
        raise ValueError("Invalid SIM-01 identity or proxy evidence") from None
