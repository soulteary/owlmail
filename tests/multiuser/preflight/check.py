"""Offline inventory checks. Never connect to a deployment or authorize a release."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
DECISION = {"scope": "inventory_only", "release_approved": False, "public_gate": "keep_closed"}
FLAGS = {
    "stable_nonreused_id", "independent_control", "automatic_consumption",
    "persistent_ledger", "result_writeback", "implicit_tls", "no_external_fallback",
    "build_only", "restore_isolated",
}
NUMBERS = {"smtp_backend_count", "runtime_uid", "runtime_gid", "rpo_seconds", "rto_seconds"}
CHOICES = {
    "claim_policy": ("explicit-history", "verified-email"),
    "delivery_mode": ("legacy", "native"),
    "format": ("binary", "oci"),
}
MOCK_HASHES = {
    key + "_sha256": hashlib.sha256(("SIM-" + key).encode("ascii")).hexdigest()
    for key in ("candidate", "gated")
}


# Keep this inventory check usable without an artifact directory or a Git checkout.
# test_batch17 verifies these laboratory program digests against the P02 manifest.
P02_HASHES = {
    "ed11ec92e63fa6a55b133bfe7645cf833ed5a2d75934f82d1cb8a59d2e5f14cf",
    "cb7a7a84296a5857f2ca6abb55dc361449ebaab64d4e4da1404c11c7ffe1c621",
    "3962309e01d5586624fce4a2079a7f15defde498b0d078d518ef8cb7e648d683",
    "be243a4ac0e054524b43645609079306001c6f4ccc0a28d425609aeb381169b7",
}


# Ordinary local review executables used with synthetic identities. Keep their
# known hashes out of restricted inventories even if a record is relabelled.
P04_LAB_HASHES = {
    "2cbe52be994c13f8343a056fa6ffcb4c2d3f72d7c61982a376a386849a6d70f0",
    "ccba401e8393ae447dbe4386762f68dcac4431aee5ca12764da956364eec5be8",
}


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique_keys)


def valid(field, value, mock):
    if field in FLAGS:
        return type(value) is bool
    if field in NUMBERS:
        return type(value) is int and value >= 0
    if not isinstance(value, str):
        return False
    if field in CHOICES:
        return value in CHOICES[field]
    if field.endswith("_ref") or field == "storage_type":
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{1,63}", value):
            return False
        if value.lower() in {"unknown", "pending", "none", "null", "todo", "tbd", "na", "unset"}:
            return False
        return field == "storage_type" or mock == value.upper().startswith("SIM-")
    if field == "platform":
        return bool(re.fullmatch(r"[a-z][a-z0-9]*/[a-z][a-z0-9_]*", value))
    if field.endswith("_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", value) or value == "0" * 64:
            return False
        if mock and field in MOCK_HASHES:
            return value == MOCK_HASHES[field]
        return value not in MOCK_HASHES.values() and value not in P02_HASHES and value not in P04_LAB_HASHES
    if field.endswith("_utc") and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        try:
            datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
            return True
        except ValueError:
            return False
    return False


def inspect(data):
    """Only return fixed labels and field names. Never copy input values to diagnostics."""
    template = read(HERE / "target.example.json")
    if (not isinstance(data, dict) or data.keys() != template.keys()
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or data["kind"] not in ("target", "mock")):
        raise ValueError("invalid inventory")
    mock = data["kind"] == "mock"
    missing, blocked, invalid = [], [], []
    for group in ("common", "T02.0", "T16.0", "T17.0"):
        row = data[group]
        if not isinstance(row, dict) or row.keys() != template[group].keys():
            raise ValueError("invalid section")
        for key, value in row.items():
            field = group + "." + key
            if value is None:
                if key == "history_continuity_ref" and row["claim_policy"] != "verified-email":
                    continue
                if key.endswith("_manifest_sha256") and row["format"] != "oci":
                    continue
                missing.append(field)
            elif not valid(key, value, mock):
                invalid.append(field)
            elif key in FLAGS and not value:
                blocked.append(field)
            elif key.endswith("_owner_ref") and value == data["common"]["reviewer_ref"]:
                blocked.append(field + ".reviewer_conflict")
    result = dict(DECISION, kind=data["kind"], missing=missing, blocked=blocked, invalid=invalid)
    if invalid:
        return 2, dict(result, status="invalid")

    common, identity, delivery, release = (data[k] for k in ("common", "T02.0", "T16.0", "T17.0"))

    def distinct(label, *items):
        known = [item for item in items if item is not None]
        if len(set(known)) != len(known):
            blocked.append(label)

    def agree(label, *items):
        if len(set(items) - {None}) > 1:
            blocked.append(label)

    distinct("T02.0.participants", identity["participant_a_ref"], identity["participant_b_ref"])
    distinct("T02.0.channels", identity["channel_a_ref"], identity["channel_b_ref"], common["inbox_ref"])
    agree("T16.0.domain", identity["domain_ref"], delivery["domain_ref"])
    agree("T16.0.smtp_target", common["inbox_ref"], delivery["smtp_target_ref"])
    agree("T16.0.metamta", delivery["phorge_db_ref"], delivery["outbox_db_ref"], delivery["mailer_db_ref"])
    if delivery["delivery_mode"] == "legacy":
        blocked.append("T16.0.native_gap")
    if delivery["smtp_backend_count"] not in (None, 1):
        blocked.append("T16.0.smtp_backend_count")

    distinct("T17.0.executables", release["candidate_sha256"], release["gated_sha256"])
    distinct("T17.0.manifests", release["candidate_manifest_sha256"], release["gated_manifest_sha256"])
    if release["format"] == "binary" and any(release[k] for k in release if k.endswith("_manifest_sha256")):
        blocked.append("T17.0.unexpected_oci")
    distinct("T17.0.restore_overlap", release["mail_root_ref"], release["control_ref"],
             release["backup_medium_ref"], release["restore_target_ref"], release["rollback_ref"])
    start, end = release["freeze_start_utc"], release["freeze_end_utc"]
    if start and end and start >= end:
        blocked.append("T17.0.freeze_window")
    if release["rto_seconds"] == 0:
        blocked.append("T17.0.rto_seconds")
    if blocked or missing:
        return 1, dict(result, status="blocked" if blocked else "incomplete")
    return 0, dict(result, status="mock_consistent" if mock else "needs_human_review")


def main(args):
    try:
        if len(args) != 1:
            raise ValueError("one file required")
        code, result = inspect(read(args[0]))
    except (OSError, ValueError, RecursionError):
        code, result = 2, dict(DECISION, status="invalid", error="check_file_and_schema")
    print(json.dumps(result, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
