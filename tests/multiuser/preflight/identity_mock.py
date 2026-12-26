"""T02.1 for SIM-01. Model only synthetic decisions, never live authentication."""
from dataclasses import dataclass, replace
from typing import Optional

from rehearsal_common import require_mock


TTL = 24 * 60 * 60
USER, EMAIL, VERIFIED = "X-Auth-User", "X-Auth-Email", "X-Auth-Email-Verified"


def _address(value):
    # The fixture uses ASCII addresses only. Keep case and plus tags before @.
    local, _, domain = value.partition("@")
    return local + "@" + domain.lower() if local and domain else ""


@dataclass(frozen=True)
class _Proof:
    subject: str
    destination: str
    inbox: str
    source: str = "herald-email-challenge"
    channel: str = "email"
    matched: bool = True
    successful: bool = True
    version: int = 1


@dataclass(frozen=True)
class _Login:
    subject: str
    email: str = ""
    proof: Optional[_Proof] = None
    method: str = "warden"
    session: bool = True

    def refresh(self, subject, email):
        if subject != self.subject:
            return _Login("")
        keep = _address(email) and _address(email) == _address(self.email)
        return replace(self, email=email, proof=self.proof if keep else None)

    def verified(self, channels, age):
        p = self.proof
        return bool(self.session and self.method == "warden" and p and p.version == 1
                    and p.successful and p.matched and p.channel == "email"
                    and p.source == "herald-email-challenge" and 0 <= age < TTL
                    and self.subject == p.subject and channels.get(p.subject) == p.inbox
                    and _address(self.email) and _address(self.email) == _address(p.destination))


def _forward(client, response, authenticated):
    """Remove client identity fields and import only the three approved response fields."""
    allowed = (USER, EMAIL, VERIFIED)
    if not authenticated:
        return {}
    strip = {h.lower() for h in allowed}
    fields = {k: v for k, v in client.items() if k.lower() not in strip}
    fields.update({k: response[k] for k in allowed if k in response})
    return fields


def run(data):
    require_mock(data)
    cfg = data["T02.0"]
    namespace = cfg["namespace_ref"]
    a, b = cfg["participant_a_ref"], cfg["participant_b_ref"]
    channels = {a: cfg["channel_a_ref"], b: cfg["channel_b_ref"]}
    if (cfg["claim_policy"] != "explicit-history" or not cfg["stable_nonreused_id"]
            or not cfg["independent_control"] or a == b
            or len({*channels.values(), data["common"]["inbox_ref"]}) != 3):
        raise ValueError("Expected two independent SIM-01 identities and explicit-history")
    addr_a, addr_b = "a@orchard.test", "b@orchard.test"
    pending = {addr_a: "SIM-Past-A", addr_b: "SIM-Past-B"}
    boxes = {("SIM-Other", a): ["SIM-Outside"]}
    routes, cases = {}, {}
    alice = _Login(a, addr_a, _Proof(a, addr_a, channels[a]))
    bob = _Login(b, addr_b, _Proof(b, addr_b, channels[b]))

    def visit(name, login, expected, *, age=0, peer=True, auth="ok", control=True, visible=(), client=None):
        response = {USER: login.subject, EMAIL: login.email, VERIFIED: login.verified(channels, age),
                    "namespace": "SIM-Other"}
        fields = _forward(client or {}, response, auth == "ok")
        subject = fields.get(USER)
        address = _address(fields.get(EMAIL, ""))
        current, history = [], "none"
        if auth == "timeout":
            status, state = 503, "unavailable"
        elif not peer or not subject:
            status, state = 401, "unauthorized"
        elif not control:
            status, state = 503, "unavailable"
        else:
            status = 200
            current = boxes.setdefault((namespace, subject), [])
            if not address:
                state = "unbound"
            elif not fields[VERIFIED]:
                state = "verification_required"
            elif routes.get(address, subject) != subject:
                state = "conflict"
            else:
                state = "bound"
                routes[address] = subject
                if address in pending:
                    history = "retained"
        if state != expected or tuple(current) != visible:
            raise ValueError("Unexpected mock identity decision at " + name)
        cases[name] = dict(status=status, delivery_state=state, history_state=history,
                           visible=list(current), forwarded=bool(fields) and peer)

    visit("untrusted_peer", alice, "unauthorized", peer=False, client={"X-Forwarded-For": "SIM-ForwardAuth"})
    visit("auth_failed", alice, "unauthorized", auth="failed")
    visit("auth_timeout", alice, "unavailable", auth="timeout")
    visit("missing_subject", _Login("", addr_a), "unauthorized")
    visit("no_email", _Login(a), "unbound")
    visit("missing_evidence", _Login(a, addr_a), "verification_required")
    visit("client_fields_removed", _Login(a, addr_a), "verification_required",
          client={USER: b, EMAIL: addr_b, VERIFIED: True})
    visit("non_session", replace(alice, session=False), "verification_required")
    visit("non_warden", replace(alice, method="other"), "verification_required")
    for source in ("password", "sms", "totp", "directory", "amr"):
        visit(source, replace(alice, proof=replace(alice.proof, source=source)), "verification_required")
    for name, change in (
        ("wrong_channel", dict(channel="sms")), ("wrong_inbox", dict(inbox=channels[b])),
        ("wrong_subject", dict(subject=b)), ("wrong_version", dict(version=2)),
        ("challenge_mismatch", dict(matched=False)),
        ("challenge_failed", dict(successful=False)), ("local_case", dict(destination="A@orchard.test")),
        ("plus_tag", dict(destination="a+tag@orchard.test")),
    ):
        visit(name, replace(alice, proof=replace(alice.proof, **change)), "verification_required")
    visit("future_evidence", alice, "verification_required", age=-1)
    if routes:
        raise ValueError("An unverified address created a route")

    visit("verified_a", alice, "bound")
    visit("verified_b", bob, "bound")
    verified_routes = routes.copy()  # Before the business notification in step 4.
    if verified_routes != {addr_a: a, addr_b: b} or len(pending) != 2:
        raise ValueError("Unexpected mock routes or history")

    # Separate controls for an existing mailbox. No address is reassigned.
    existing = ("SIM-Existing-A",)
    boxes[namespace, a].extend(existing)
    same = alice.refresh(a, "a@ORCHARD.TEST")
    visit("before_expiry", same, "bound", age=TTL - 1, visible=existing)
    visit("expired", same, "verification_required", age=TTL, visible=existing)
    changed = alice.refresh(a, "a2@orchard.test")
    visit("email_changed", changed, "verification_required", visible=existing)
    visit("email_restored", changed.refresh(a, addr_a), "verification_required", visible=existing)
    refreshed = alice.refresh(b, addr_b)
    visit("subject_changed", refreshed, "unauthorized", auth="ok" if refreshed.subject else "failed")
    visit("control_unavailable", alice, "unavailable", control=False)
    competing = _Login(b, addr_a, _Proof(b, addr_a, channels[b]))
    visit("conflict", competing, "conflict")
    if routes != verified_routes or len(pending) != 2:
        raise ValueError("A control changed routing or exposed history")
    return dict(kind="mock", task="T02.1", namespace=namespace, claim_policy=cfg["claim_policy"],
                verified_routes=verified_routes, retained=len(pending), assertion_ttl_seconds=TTL,
                cases=cases, case_count=len(cases))
