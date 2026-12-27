"""Block review-only multiuser builds before uploads, registry login or release staging."""
import json
from pathlib import Path


def distributable(schema):
    # The review tree inherits the public gate marker for the published version.
    # Its additional policy and scope markers must never travel with a public build.
    return (isinstance(schema, dict)
            and schema.get("x-owlmail-mode") == "multiuser"
            and schema.get("x-owlmail-public-startup-gated") is True
            and not any(key.startswith("x-owlmail-review-") for key in schema))


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    if not distributable(json.loads((root / "openapi/multiuser.json").read_bytes())):
        raise SystemExit("Review-only or changed multiuser contract. Public distribution stopped.")
