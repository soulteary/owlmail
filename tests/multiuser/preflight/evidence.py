"""Cross-check a restricted target inventory and its review index, offline."""
from hashlib import sha256
import json
import sys

import check


DECISION = dict(check.DECISION, scope="target_evidence_index_only", pilot_approved=False,
                human_review_performed=False)
OWNERS = {"T02": "identity_owner_ref", "T16": "delivery_owner_ref", "T17": "release_owner_ref"}
ARTIFACTS = ("platform", "format", "manifest_ref", "candidate_sha256", "gated_sha256",
             "candidate_manifest_sha256", "gated_manifest_sha256")
COMMON = ("environment_ref", "run_ref", "config_ref", "reviewer_ref")
FIELDS = (*COMMON, "inventory_sha256", "owner_ref", "evidence_ref", "signoff_ref")


def inventory_digest(inventory):
    # Same parsed-JSON convention as SIM-01. This covers every inventory field,
    # including the selected policy, reviewed binary pair and platform manifests.
    return sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest()


def target_inventory(inventory):
    if not isinstance(inventory, dict) or inventory.get("kind") != "target":
        raise ValueError("Target inventory required")
    code, result = check.inspect(inventory)
    result.update(DECISION)
    if code != 2:
        reviewer = inventory["common"]["reviewer_ref"]
        participants = inventory["T02.0"]
        if reviewer is not None and reviewer in (participants["participant_a_ref"], participants["participant_b_ref"]):
            result["blocked"].append("T02.0.participant_reviewer_conflict")
            return 1, dict(result, status="blocked")
    return code, result


def inspect(inventory, index):
    """A consistent index still needs an independent review of the actual records."""
    _, result = target_inventory(inventory)
    if (not isinstance(index, dict) or index.keys() != {"schema_version", "kind", "artifacts", *OWNERS}
            or type(index["schema_version"]) is not int or index["schema_version"] != 1
            or index["kind"] != "target_evidence"):
        raise ValueError("Target evidence index required")
    scoped = inventory_digest(inventory)
    common, build = inventory["common"], inventory["T17.0"]
    documents = set()
    for group in ("artifacts", *OWNERS):
        row = index[group]
        fields = ARTIFACTS if group == "artifacts" else FIELDS
        if not isinstance(row, dict) or row.keys() != set(fields):
            raise ValueError("Invalid evidence record")
        if group == "artifacts":
            expected = build
        else:
            expected = dict(common, inventory_sha256=scoped,
                            owner_ref=inventory[group + ".0"][OWNERS[group]])
        for key in fields:
            label = "index." + group + "." + key
            value = row[key]
            if value is None:
                if key.endswith("_manifest_sha256") and build["format"] != "oci":
                    continue
                result["missing"].append(label)
            elif not check.valid(key, value, mock=False):
                result["invalid"].append(label)
            elif key in ("evidence_ref", "signoff_ref"):
                if value in documents:
                    result["blocked"].append(label + ".reused")
                documents.add(value)
            elif value != expected[key]:
                result["blocked"].append(label + ".mismatch")
    if result["invalid"]:
        return 2, dict(result, status="invalid")
    if result["blocked"] or result["missing"]:
        return 1, dict(result, status="blocked" if result["blocked"] else "incomplete")
    return 0, dict(result, status="needs_human_review")


def main(args):
    try:
        if len(args) != 2:
            raise ValueError("Two files required")
        if args[0] == "--inventory-sha256":
            inventory = check.read(args[1])
            code, report = target_inventory(inventory)
            report["scope"] = "target_inventory_digest_only"
            if code == 0:
                report["inventory_sha256"] = inventory_digest(inventory)
        else:
            code, report = inspect(check.read(args[0]), check.read(args[1]))
    except (OSError, ValueError, RecursionError):
        code, report = 2, dict(DECISION, status="invalid", error="check_files_and_schemas")
    print(json.dumps(report, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
