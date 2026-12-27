"""T16.2. Observe both personal inboxes with fresh, read-only local browser contexts."""
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import context19
import lab
from lab import Failure, require
import notifications_mock as model

STAGES = ("first_login", "post", "control", "read", "deleted", "final")
ADDRESSES = {model.A: "a2@example.test", model.B: "a@example.test"}
SCRIPT = context19.MULTIUSER / "browser/notifications.cjs"
ERROR = "SIM-01 browser observation failed"


def _request(ids, addresses, raw_by_label, stage):
    """Select only currently visible samples. Deleted IDs can remain in the private map."""
    require(stage in STAGES and addresses == ADDRESSES and len(set(ids.values())) == len(ids), ERROR)
    people = {}
    for user in ADDRESSES:
        letter = user[-1]
        items = []
        if stage != "first_login":
            groups = [letter]
            if user != model.A or stage not in ("deleted", "final"):
                groups.append("AB")
            for group in groups:
                label = f"SIM-Copy-E-post-{group}-{letter}"
                event = "SIM-Event-E-post-" + group
                raw = raw_by_label[label]
                require(raw == model._mime(event, model.ADDRESSES[user]), ERROR)
                items.append(dict(id=ids[label], subject=event, source=sha256(raw).hexdigest(),
                                  calendar=sha256(model._calendar(event)).hexdigest(),
                                  read=stage == "read" and letter == "A" and group == "AB"))
        if stage not in ("first_login", "post") and not (stage == "final" and user == model.A):
            label = "SIM-Control-E-" + letter
            raw = raw_by_label[label]
            require(raw == model._mime("SIM-Control-E"), ERROR)
            items.append(dict(id=ids[label], subject="SIM-Control-E", source=sha256(raw).hexdigest(),
                              calendar=None, read=False))
        require(all(isinstance(item["id"], str) and item["id"] for item in items), ERROR)
        people[user] = items
    return people


def _verify(stage, people, observed):
    """Validate the browser's actual downloads without extracting or reporting private names."""
    require(isinstance(observed, dict) and observed.keys() == people.keys(), ERROR)
    visible, read, calendars, entries = {}, {}, {}, {}
    for user, items in people.items():
        data = observed[user]
        expected = {row["id"] + ".eml": row["source"] for row in items}
        require(data["ids"] == sorted(row["id"] for row in items)
                and data["read"] == sorted(row["id"] for row in items if row["read"])
                and data["calendars"] == sorted(row["calendar"] for row in items if row["calendar"]), ERROR)
        visible[user], read[user], calendars[user] = len(data["ids"]), len(data["read"]), len(data["calendars"])
        if not items:
            require(data["archive"] is None, ERROR)
            entries[user] = 0
            continue
        with ZipFile(BytesIO(b64decode(data["archive"], validate=True))) as archive:
            require(sorted(archive.namelist()) == sorted(expected), ERROR)
            for entry in archive.infolist():
                require(entry.file_size < 65536 and sha256(archive.read(entry)).hexdigest() == expected[entry.filename],
                        ERROR)
            entries[user] = len(archive.namelist())
    return dict(stage=stage, engine="chromium", visible=visible, read=read, zip_entries=entries,
                calendars=calendars, rendered=True, source_matches=True, zip_matches=True,
                read_only=True, target_tested=False)


def observe(client, ids, addresses, raw_by_label, stage):
    """Optional only. No browser launch or package resolution on the offline or volume path."""
    try:
        require(lab.HOST == "127.0.0.1" and type(client.web) is int and 0 < client.web < 65536, ERROR)
        people = _request(ids, addresses, raw_by_label, stage)
        with TemporaryDirectory(prefix="sim-01-browser-") as folder:
            env = lab.environment(Path(folder))
            env["NODE_PATH"] = os.environ.get("NODE_PATH") or str(context19.REPO / "tests/browser/node_modules")
            for key in ("PLAYWRIGHT_BROWSERS_PATH", "CHROME_BIN"):
                if os.environ.get(key):
                    env[key] = str(Path(os.environ[key]).resolve(strict=True))
            result = subprocess.run(["node", SCRIPT], input=json.dumps(dict(port=client.web, people=people)),
                                    env=env, cwd=folder, capture_output=True, text=True, timeout=65, check=True)
            return _verify(stage, people, json.loads(result.stdout))
    except Exception:
        # Never include child output, local IDs, addresses, archive bytes or paths in a failure.
        raise Failure(ERROR) from None
