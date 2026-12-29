"""Reduce locally generated counts-only receipts to an aggregate review."""

from .core import ROLES
from .exports import build_receipt


def build_summary(export, policy, *, donor_crosswalk=None):
    receipt = build_receipt(export, policy, counts_only=True, donor_crosswalk=donor_crosswalk)
    statuses = dict.fromkeys(("eligible", "incomplete", "blocked"), 0)
    roles = {r: {"rows": 0, "unlabelled_rows": 0, "folds_present": 0} for r in ROLES}
    levels = {}
    for fold in receipt["folds"].values():
        statuses[fold["status"]] += 1
        for role, counts in fold["partitions"].items():
            roles[role]["folds_present"] += 1
            for name in ("rows", "unlabelled_rows"):
                roles[role][name] += counts[name]
        for name, level in fold["levels"].items():
            item = levels.setdefault(name, {
                "required": name in policy.required_levels,
                "folds_with_crossings": 0, "folds_with_unresolved": 0,
                "crossing_key_instances": 0, "unresolved_rows": 0,
            })
            unresolved = sum(p["unresolved_rows"] for p in level["partitions"].values())
            item["folds_with_crossings"] += int(level["crossing_keys"] > 0)
            item["folds_with_unresolved"] += int(unresolved > 0)
            item["crossing_key_instances"] += level["crossing_keys"]
            item["unresolved_rows"] += unresolved
    return {
        "kind": "split-summary", "format_version": 1, "status": receipt["status"],
        "cell_scope": policy.cell_scope, "fold_count": len(receipt["folds"]),
        "fold_statuses": statuses, "partitions": roles, "levels": levels,
    }
