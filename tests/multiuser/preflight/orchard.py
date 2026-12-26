"""Fictional SIM-Orchard walkthrough. All state lives in one call."""

from hashlib import sha256
import json

import check


def snapshot(state):
    payload = json.dumps(state, sort_keys=True).encode()
    return payload, sha256(payload).digest()


def reopen(payload, expected):
    if sha256(payload).digest() != expected:
        raise ValueError("Mock snapshot changed")
    return json.loads(payload)


def _walkthrough(data):
    """Model only the reviewed mock. No service, network or data volume access."""
    code, inventory = check.inspect(data)
    if code or inventory["kind"] != "mock" or data["common"]["environment_ref"] != "SIM-Orchard":
        raise ValueError("SIM-Orchard mock required")
    identity = data["T02.0"]
    a, b = identity["participant_a_ref"], identity["participant_b_ref"]
    if identity["claim_policy"] != "explicit-history":
        raise ValueError("Expected explicit-history")

    stages = []
    state = {"routes": {}, "messages": {}, "ledger": {}, "projection": {}}

    def bind(address, owner, verified):
        if not verified:
            return "verification_required"
        if state["routes"].get(address) not in (None, owner):
            return "conflict"
        state["routes"][address] = owner
        return "bound"

    def receive(address, copy_id):
        owner = state["routes"].get(address)
        if owner == "blocked" or copy_id in state["messages"]:
            raise ValueError("Blocked route or duplicate copy")
        # Capture ownership at delivery. Future route changes leave this copy alone.
        digest = sha256(("Mock content for " + copy_id).encode()).hexdigest()
        state["messages"][copy_id] = {"owner": owner, "address": address, "sha256": digest}

    def checkpoint(stage, expected):
        owners = [msg["owner"] for msg in state["messages"].values()]
        counts = (owners.count(a), owners.count(b), owners.count(None))
        if counts != expected or sum(counts) != len(owners):
            raise ValueError("Unexpected ownership at " + stage)
        stages.append({"stage": stage, "A": counts[0], "B": counts[1],
                       "retained": counts[2], "total": len(owners)})

    old, new, other = "a@orchard.test", "a2@orchard.test", "b@orchard.test"
    receive(old, "SIM-Past-A")
    receive(other, "SIM-Past-B")
    checkpoint("before_login", (0, 0, 2))
    unverified = bind(old, a, False)
    if unverified != "verification_required" or state["routes"]:
        raise ValueError("Unexpected unverified binding")
    if bind(old, a, True) != "bound" or bind(other, b, True) != "bound":
        raise ValueError("Expected two verified bindings")
    checkpoint("verified", (0, 0, 2))
    receive(old, "SIM-Copy-A-01")

    # Only B's calendar notification is tracked in the model ledger.
    key, copy_id = "SIM-Delivery-01", "SIM-Copy-B-01"
    record = {"event_id": "SIM-Event-01", "mail_id": "SIM-Mail-01", "outbox_id": "SIM-Outbox-01",
              "task_id": "SIM-Task-01", "delivery_id": key, "copy_id": copy_id,
              "revision": 0, "attempt": 0, "state": "prepared"}
    state["ledger"][key] = record
    record.update(state="submitting", revision=1, attempt=1)
    receive(other, copy_id)
    record.update(state="accepted", revision=2)
    state = reopen(*snapshot(state))  # Restart after acceptance interrupts the PHP writeback.
    checkpoint("new_mail_restart", (1, 1, 2))
    accepted = state["ledger"][key]
    before = state["projection"].get(key) != accepted["revision"]
    state["projection"][key] = accepted["revision"]
    after = state["projection"].get(key) != accepted["revision"]
    if not before or after or accepted != record or accepted["attempt"] != 1:
        raise ValueError("Expected a writeback-only retry")

    state["routes"].update({old: "blocked", other: "blocked"})
    receive(new, "SIM-Past-A2")
    checkpoint("blocked", (1, 1, 3))
    conflict = bind(old, b, True)
    if bind(new, a, True) != "bound" or conflict != "conflict" or state["routes"][old] != "blocked":
        raise ValueError("Changing an address must not transfer the old route")
    checkpoint("rotated", (1, 1, 3))
    state["routes"][old] = b  # Separate operator decision for future mail only.
    receive(new, "SIM-Copy-A-02")
    receive(old, "SIM-Copy-B-02")
    state = reopen(*snapshot(state))
    checkpoint("reassigned_restart", (2, 2, 3))

    backup = snapshot(state)
    restored = reopen(*backup)
    restarted = reopen(*snapshot(restored))
    owners = {name: msg["owner"] for name, msg in restarted["messages"].items()}
    tracked = sum(name == accepted["copy_id"] for name in owners)
    if (restarted != state or len(owners) != 7 or tracked != 1 or owners[copy_id] != b
            or owners["SIM-Copy-A-01"] != a or owners["SIM-Copy-B-02"] != b
            or restarted["routes"] != {new: a, old: b, other: "blocked"}
            or restarted["ledger"] != {key: record} or restarted["projection"] != {key: 2}):
        raise ValueError("Recovery changed ownership, content or delivery state")

    return restarted, {
        "kind": "mock",
        "scope": "In-memory simulation only. No services, delivery or elapsed-time measurements.",
        "identity": {"claim_policy": identity["claim_policy"], "first_unverified": unverified,
                     "before_reassignment": conflict, "stages": stages, "owners": owners},
        "delivery": {**accepted, "projection_pending_before": before, "projection_pending_after": after,
                     "writeback_only": True},
        "recovery": {"messages": len(owners), "delivery_records": len(restarted["ledger"]),
                     "tracked_copies": tracked, "restored": restored == state,
                     "restart_matches": restarted == restored, "timing_measured": False},
    }


def simulate(data):
    return _walkthrough(data)[1]


def rehearsal_state(data):
    """Fresh seven-message reference used to reconcile the new rehearsal."""
    from rehearsal_common import require_mock

    require_mock(data)
    return _walkthrough(data)[0]
