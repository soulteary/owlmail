"""T17.4. Cross-check SIM-01 subjects, delivery and restored ownership."""
from copy import deepcopy

import context19
from delivery_mock import COPY
from lab import Failure
from rehearsal_common import require_mock
import review_decision
import signoff
from signoff import _digest


def _check(ok):
    if not ok:
        raise ValueError("Inconsistent SIM-01 identity chain")


def _review(data, reference, stages, live):
    # Reconstruct the role evidence from the direct observations, before using it as a join key.
    review = stages["T02.3"]
    expected = review_decision.review(data, reference, stages, live=live)
    _check(_digest(review) == _digest(expected))
    scope = review["scope"]
    cfg = data["T02.0"]
    reviewer = data["common"]["reviewer_ref"]
    duty = stages["T16.4"]["roles"]
    subjects = scope["subjects"]
    roles = [*subjects, scope["identity_owner_ref"], scope["proxy_owner_ref"], reviewer]
    review_digest = _digest(review)
    program = review["sources"]["program"]
    _check(len(set(roles)) == len(roles) == 5
           and reviewer == scope["reviewer_ref"] == duty["records"]["independent"]["owner_ref"]
           == duty["duty"]["independent_review"]
           and reviewer not in {duty["records"][r]["owner_ref"] for r in ("business", "operations")}
           and scope["domain_ref"] == cfg["domain_ref"] == data["T16.0"]["domain_ref"]
           and stages["T16.4"]["sources"]["program"] == program
           and stages["T16.4"]["sources"]["stages"]["T02.3"] == review_digest
           and all(stages[key]["sources"]["T02.3"] == review_digest for key in ("T17.2", "T17.3")))
    if live:
        for candidate in (stages["T17.2"]["observed_program"], stages["T17.3"]["lab"]["program"]):
            _check({k: candidate[k] for k in program} == program)
    return roles


def _recipients(offline, stages):
    # The calendar is the fixed offline projection. Only the outer loopback record
    # carries the platform's identity and first-delivery checksums.
    review, first, business = (stages[k] for k in ("T02.3", "T16.1", "T16.2"))
    people, calendar = review["participants"], business["calendar"]
    _check(calendar["review_sha256"] == offline["T02.3"]["review_sha256"]
           and calendar["first_delivery_sha256"] == _digest(offline["T16.1"])
           and calendar["policy"] == business["policy"] == offline["T02.1"]["claim_policy"]
           and business["source"] == review["source"])
    if review["source"] == "loopback":
        _check(business["review_sha256"] == review["review_sha256"]
               and business["first_delivery_sha256"] == _digest(first)
               and _digest(calendar) == _digest(offline["T16.2"]["calendar"]))
    copies = offline["T02.2"]["policies"][business["policy"]]["copies"]
    receiver = first["trace"]["receiver"]
    _check(first["record"]["copy_id"] == receiver["copy_ref"] == COPY
           and first["owner"] == receiver["owner_ref"] == copies[COPY]["reopened"]
           and receiver["body_sha256"] == first["copy_sha256"] == copies[COPY]["sha256"]
           and people[first["owner"]]["original_route"] == copies[COPY]["route"])

    # Independently derive residual ownership from the recipient, login phase and deletion.
    rows = calendar["receipts"]
    controls = calendar["control"]["copies"]
    wanted = {f"SIM-Copy-E-{phase}-{group}-{u}" for phase in ("pre", "post")
              for group in ("A", "B", "AB") for u in group}
    _check(len(rows) == 8 and {r["copy_id"] for r in rows} == wanted and len(controls) == 2
           and {r["copy_id"] for r in controls} == {"SIM-Control-E-A", "SIM-Control-E-B"})
    expected = {}
    for row in [*rows, *controls]:
        label, user, phase = row["copy_id"], row["subject"], row.get("phase", "control")
        _check(user == "SIM-" + label[-1] and row["route"] == people[user]["current_route"]
               and (label.startswith("SIM-Control-E-") if phase == "control" else
                    phase in ("pre", "post") and label.startswith("SIM-Copy-E-" + phase + "-"))
               and row["deleted"] is (label in ("SIM-Control-E-A", "SIM-Copy-E-post-AB-A")))
        if not row["deleted"]:
            expected[label] = dict(owner="isolated" if phase == "pre" else user, read=False, route=row["route"],
                                   copy_sha256=row["copy_sha256"], ics_sha256=row.get("ics_sha256"))
    _check(_digest(expected) == _digest(business["final"]))
    return len(rows)


def _history(offline, stages, live):
    review = stages["T02.3"]
    scope = review["scope"]
    routes = scope["routes"]
    history = offline["T02.2"]["policies"]["explicit-history"]["copies"]
    owners = {label: row["reopened"] for label, row in history.items()}
    visible = {}
    for user, participant in review["participants"].items():
        route = routes[participant["current_route"]]
        labels = sorted(k for k, owner in owners.items() if owner == user)
        _check(route["owner"] == user and route["state"] == "bound"
               and offline["T02.1"]["verified_routes"][participant["original_route"]] == user
               and participant["observed"]["visible_final"] == labels
               and participant["observed"]["hidden_final"] == sorted(set(owners) - set(labels)))
        visible[user] = len(labels)

    # Compare the seven common labels only. The historical model contains four extra copies.
    graph = offline["T17.3"]["model"]["recovery"]
    expected = {key: [row["owner"] if row["state"] == "bound" else row["state"], row["revision"]]
                for key, row in routes.items()}
    _check(_digest(graph["routes"]) == _digest(expected))
    for user in visible:
        actual = sorted(k for k, row in graph["copies"].items() if row["owner"] == user)
        _check(sorted(graph["visible"][user]) == actual
               and sorted(set(actual).intersection(owners)) == review["participants"][user]["observed"]["visible_final"])
    for label, owner in owners.items():
        restored = graph["copies"][label]
        isolated = owner == "isolated"
        _check(restored["route"] == history[label]["route"]
               and restored["owner"] == (None if isolated else owner)
               and restored["role"] == ("retained" if isolated else "personal"))
    if live:
        _lab(stages, owners, visible, routes)
    return owners, visible


def _lab(joint, owners, visible, routes):
    lab = joint["T17.3"]["lab"]
    delta = lab["delta"]
    route = routes[delta["route_ref"]]
    _check(joint["owners"] == owners and _digest(lab["checkpoint"]["routes"]) == _digest(routes)
           and lab["checkpoint"]["isolated"] == list(owners.values()).count("isolated")
           and route["state"] == "bound" and delta["route_ref"] == "SIM-Route-A"
           and delta["recipient_ref"] == route["owner"] and delta["revision"] == route["revision"])
    for name in ("recovery", "rollback"):
        recovered = lab[name]
        _check(recovered["snapshot"]["same_ids"] is True and recovered["snapshot"]["cross_read_status"] == 404
               and _digest(recovered["snapshot"]["visible"]) == _digest(visible)
               and _digest({user: v["total"] for user, v in recovered["personal"].items()}) == _digest(visible))


def verify(data, offline, joint=None, *, reference=None):
    """Verify synthetic observations only. No participant or operator signs here."""
    require_mock(data)
    try:
        if reference is None:
            reference = signoff.run()
        roles = _review(data, reference, offline, False)
        stages = offline if joint is None else joint
        if joint is not None:
            _check(_review(data, reference, joint, True) == roles)
            review_decision.compare(offline["T02.3"], joint["T02.3"])
            _recipients(offline, offline)
        owners, visible = _history(offline, stages, joint is not None)
        count = _recipients(offline, stages)
        review, cfg = stages["T02.3"], data["T02.0"]
        return dict(source=review["source"], reviewer_ref=data["common"]["reviewer_ref"], roles=roles,
                    subjects=list(review["scope"]["subjects"]), directory_ref=cfg["directory_ref"],
                    proxy_ref=cfg["trusted_proxy_ref"], namespace=cfg["namespace_ref"], domain_ref=cfg["domain_ref"],
                    policy=cfg["claim_policy"], routes=deepcopy(review["scope"]["routes"]),
                    owners=owners, isolated=list(owners.values()).count("isolated"), visible=visible,
                    notification_receipts=count, review_sha256=review["review_sha256"],
                    scope_sha256=review["sources"]["scope_sha256"], domain_wide=False, human_signatures=[],
                    target_tested=False, pilot_approved=False, release_approved=False, public_gate="keep_closed")
    except (Failure, KeyError, ValueError, IndexError, TypeError, AttributeError, RecursionError):
        raise ValueError("Inconsistent SIM-01 identity chain") from None
