"""Read stopped, private CLI stores on read-only mounts without a network."""
from email import policy
from email.parser import BytesParser
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import sys


def expected_u1():
    return {
        (subject, address): (owner, None)
        for subject, address, owner in [
            ("past-a", "a", "a"), ("past-b", "b", "b"), ("past-new", "new", "a"),
            ("future-a", "a", "a"), ("future-b", "b", "b"), ("future-new", "new", "a"),
            ("reassigned", "a", "b"),
        ]
    }


def expected_u2(name, reports):
    result = {("U2-control-shared", "b"): ("b", None)}
    for period in ("pre", "post"):
        for group, recipients in reports[period + "-" + name].items():
            for who, receipt in recipients.items():
                if (period, group, who) == ("post", "AB", "A"):
                    continue  # A deleted its own shared notification.
                assert receipt["label"] == f"U2-{period}-{name}-{group}"
                result[(receipt["label"], who.lower())] = (who.lower(), receipt)
    assert len(result) == 8
    return result


def inspect(name, lab, reports):
    root = Path("/") / name
    db = root / "control/control.sqlite"
    wal = Path(str(db) + "-wal")
    assert db.is_file() and not (wal.exists() and wal.stat().st_size)
    with sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True) as conn:
        assert conn.execute("PRAGMA quick_check").fetchone() == ("ok",)
        owners = dict(conn.execute("""
            SELECT i.subject, m.id FROM identity AS i
            JOIN mailbox AS m ON m.id=i.personal_mailbox_id AND m.owner_identity_id=i.id
            WHERE i.namespace='main' AND m.state='personal'
        """))
        assert set(owners) == {lab + "-a", lab + "-b"} and len(set(owners.values())) == 2
        states = dict(conn.execute("SELECT id, state FROM mailbox"))
    expected = expected_u2(name, reports) if reports else expected_u1()
    count = len(expected)
    pending = {}
    directory = root / "mail"
    metadata = directory / ".owlmail-meta"
    ids = {path.stem for path in directory.glob("*.eml")}
    assert len(ids) == count and ids == {path.stem for path in metadata.glob("*.json")}
    for identifier in ids:
        meta = json.loads((metadata / (identifier + ".json")).read_bytes())
        assert meta["id"] == identifier and not meta["read"]
        ownership = meta["ownership"]
        assert ownership["ingestAccountId"] == "gorge"
        assert ownership["matchedRecipients"] == meta["envelope"]["to"]
        recipient, = ownership["matchedRecipients"]
        assert re.fullmatch(r"(?:a|b|new)@example\.test", recipient)
        alias = recipient.partition("@")[0]
        with (directory / (identifier + ".eml")).open("rb") as fp:
            msg = BytesParser(policy=policy.default).parse(fp)
        subject = str(msg["Subject"])
        if reports:
            subject = re.search(r"U2-[a-zA-Z-]+$", subject)[0]
        owner, receipt = expected.pop((subject, alias))
        box = ownership["mailboxId"]
        if name == "explicit" and subject.startswith(("U2-pre-", "past-")):
            assert states[box] == "pending" and pending.setdefault(alias, box) == box
        else:
            assert box == owners[lab + "-" + owner]
        if receipt:
            assert "Agenda " + subject in msg.get_body(("plain",)).get_content()
            assert subject in msg.get_body(("html",)).get_content()
            part, = msg.iter_attachments()
            assert part.get_filename() == receipt["attachment"] and part.get_content_type() == "text/calendar"
            assert sha256(part.get_payload(decode=True)).hexdigest() == receipt["sha256"]
    assert not expected and len(set(pending.values())) == len(pending)
    assert len(pending) == (0 if name == "verified" else (2 if reports else 3))
    print(f"{name}: {count} durable messages, {len(pending)} retained mailboxes")


data = json.load(sys.stdin)
if not __debug__ or data["policies"] not in (["explicit"], ["explicit", "verified"]):
    raise RuntimeError("unexpected inspector scope")
for name in data["policies"]:
    inspect(name, data["project"], data["reports"])
