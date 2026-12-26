"""T02.3 review of a fictional SIM-01 proxy profile and selected T02.1 results."""
from copy import deepcopy

import identity_mock
from rehearsal_common import require_mock


HEADERS = ("X-Auth-User", "X-Auth-Email", "X-Auth-Email-Verified")
CONFIG = {
    "peer_source": "connection", "peer_network": "private",
    "trusted_peers": ["SIM-ForwardAuth"], "backend_ingress": ["SIM-ForwardAuth"],
    "backend_public": False, "strip_client": list(HEADERS), "copy_on_success": list(HEADERS),
    "on_failure": "deny", "on_timeout": "deny",
}
CASES = {
    "untrusted_peer": (401, "unauthorized", False),
    "auth_failed": (401, "unauthorized", False),
    "auth_timeout": (503, "unavailable", False),
    "subject_changed": (401, "unauthorized", False),
    "client_fields_removed": (200, "verification_required", True),
    "verified_a": (200, "bound", True),
    "verified_b": (200, "bound", True),
}


def _check_profile(profile, proxy):
    if (profile.get("peer_source") != "connection" or profile.get("peer_network") != "private"
            or profile.get("trusted_peers") != [proxy] or profile.get("backend_ingress") != [proxy]
            or profile.get("backend_public") is not False
            or profile.get("strip_client") != list(HEADERS) or profile.get("copy_on_success") != list(HEADERS)
            or profile.get("on_failure") != "deny" or profile.get("on_timeout") != "deny"):
        raise ValueError("Unexpected SIM-01 proxy policy")


def _check_forwarding():
    # Exercise the same pure function as T02.1, including a response that omits
    # email evidence. No incoming identity field may survive the omission.
    user, email, verified = HEADERS
    client = {user.lower(): "SIM-B", email.upper(): "b@orchard.test", verified.lower(): True}
    allowed = {user: "SIM-A", email: "a@orchard.test", verified: False}
    upstream = {**allowed, "namespace": "SIM-Other", "role": "SIM-Other"}
    if (identity_mock._forward(client, upstream, True) != allowed
            or identity_mock._forward(client, {user: "SIM-A"}, True) != {user: "SIM-A"}
            or identity_mock._forward(client, upstream, False) != {}):
        raise ValueError("SIM-01 proxy forwarding mismatch")


def review(data, identity):
    """Return only synthetic policy and case facts. No network or deployment access."""
    require_mock(data)
    cfg = data["T02.0"]
    proxy = cfg["trusted_proxy_ref"]
    profile = deepcopy(CONFIG)
    _check_profile(profile, proxy)
    if (not isinstance(identity, dict) or identity.get("kind") != "mock" or identity.get("task") != "T02.1"
            or identity.get("namespace") != cfg["namespace_ref"] or identity.get("claim_policy") != cfg["claim_policy"]
            or not isinstance(identity.get("cases"), dict)):
        raise ValueError("Expected SIM-01 identity results")
    selected = {}
    for name, (status, state, forwarded) in CASES.items():
        case = identity["cases"].get(name)
        if (not isinstance(case, dict) or case.get("status") != status or case.get("delivery_state") != state
                or case.get("forwarded") is not forwarded or case.get("visible") != []
                or case.get("history_state") != ("retained" if state == "bound" else "none")):
            raise ValueError("SIM-01 proxy case mismatch: " + name)
        selected[name] = dict(status=status, delivery_state=state, forwarded=forwarded)
    _check_forwarding()
    return {
        "kind": "mock", "target_tested": False, "owner_ref": cfg["proxy_owner_ref"], "proxy_ref": proxy,
        "config_ref": data["common"]["config_ref"], "namespace": cfg["namespace_ref"],
        "backend_ref": data["common"]["inbox_ref"], "config": profile, "cases": selected,
        "checks": {"success_allowlist": True, "missing_headers_removed": True, "failure_stopped": True},
    }
