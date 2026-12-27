"""T17.2. A bounded two-sender sample for SIM-01, without a target capacity claim."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Barrier
from time import monotonic_ns
from urllib.parse import quote

import context19
import authority
import lab
from lab import require
import loopback
from personal_notifications import USERS


WAVES = 4
SENDERS = 2
SIZE = 64 * 1024


def plan():
    return dict(waves=WAVES, concurrent_senders=SENDERS, recipients_per_message=len(USERS),
                transactions=WAVES * SENDERS, copies=WAVES * SENDERS * len(USERS),
                bytes_per_attachment=SIZE, transport="loopback_starttls", threshold_supplied=False,
                target_capacity_verified=False)


def _sample(label):
    return sha256(label.encode()).digest() * (SIZE // 32)


def _wave(client, wave):
    labels = [f"SIM-Load-{wave}-{i}" for i in range(SENDERS)]
    barrier = Barrier(SENDERS, timeout=10)

    def send(label):
        payload = _sample(label)
        barrier.wait()
        start = monotonic_ns()
        client.deliver([opts["alias"] for opts in USERS.values()], label, attachment=payload)
        return monotonic_ns() - start

    with ThreadPoolExecutor(max_workers=SENDERS) as pool:
        elapsed = list(pool.map(send, labels))
    return labels, elapsed


def _check(client, labels):
    ids, bodies = {}, {}
    for user, opts in USERS.items():
        inbox = client.mailbox(expected=labels, **opts)
        for label in labels:
            row = inbox[label]
            key = row["id"]
            require(row["read"] is False and key not in ids, "Duplicate or changed personal copy")
            ids[key] = (user, label)
            raw = client.http("GET", "/emails/{id}/raw", id=key, **opts)
            digest = sha256(raw).hexdigest()
            require(bodies.setdefault(label, digest) == digest, "Recipients have different mail")
            files = client.get("/emails/{id}", id=key, **opts)["attachments"]
            require(len(files) == 1 and files[0]["fileName"] == "proof.bin", "Missing load attachment")
            data = client.http("GET", "/emails/{id}/attachments/{filename}", id=key,
                               filename=quote(files[0]["generatedFileName"], safe=""), **opts)
            require(data == _sample(label), "Attachment bytes changed")
    for key, (owner, _) in ids.items():
        other, = [opts for user, opts in USERS.items() if user != owner]
        client.http("GET", "/emails/{id}/raw", status=404, id=key, **other)
    require(len(set(bodies.values())) == len(labels), "Lost load message")
    return ids, bodies


def exercise(candidate, gated, joint):
    samples, labels, latencies = [], [], []
    with loopback.programs(candidate, gated) as (scratch, platform, pins):
        require(platform == joint["platform"] and pins == joint["sha256"], "Different sample build")
        root = scratch / "load"
        password = lab.prepare(root, **{"claim-policy": "explicit-history", "pending-cleanup-interval": "1h"})

        def start():
            require(authority.settings(root) == joint["settings_check"], "Different sample profile")
            return lab.running(scratch / "candidate", root, password)

        with start() as client:
            for opts in USERS.values():
                client.mailbox(expected=[], **opts)
            for wave in range(WAVES):
                new, elapsed = _wave(client, wave)
                labels.extend(new)
                latencies.extend(elapsed)
                for opts in USERS.values():
                    client.mailbox(expected=labels, **opts)
                samples.append(sum(p.stat().st_size for p in (root / "mail").rglob("*") if p.is_file()))
            before = _check(client, labels)
        require(set(before[0]) == {p.stem for p in (root / "mail").glob("*.eml")}, "Wrong stored copy count")
        with start() as client:
            require(before == _check(client, labels), "Load sample changed after restart")
    return dict(plan(), restart_matches=True, per_wave_mail_bytes=samples, max_mail_bytes_sampled=max(samples),
                submission_us=[n // 1000 for n in latencies], max_submission_us=max(latencies) // 1000,
                checked_copies=len(before[0]), cross_read_status=404, temporary_data_removed=True)
