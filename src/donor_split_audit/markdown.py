"""Markdown rendering for the aggregate summary schema."""


def render_summary(summary):
    counts = summary["fold_statuses"]
    unit = "fold" if summary["fold_count"] == 1 else "folds"
    lines = [
        f"### Split audit / {summary['status']}",
        "",
        f"{summary['fold_count']} {unit} / {counts['eligible']} eligible / "
        f"{counts['incomplete']} incomplete / {counts['blocked']} blocked",
        "",
        "| Partition | Folds present | Rows | Unlabelled |",
        "| --- | ---: | ---: | ---: |",
    ]
    for role, row in summary["partitions"].items():
        lines.append(f"| {role} | {row['folds_present']} | {row['rows']} | {row['unlabelled_rows']} |")
    lines.extend([
        "",
        f"Cell scope is **{summary['cell_scope']}**. Each key counts once per fold it crosses.",
        "",
        "| Level | Required | Folds crossing | Crossing keys | Folds unresolved | Unresolved rows |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ])
    for name, row in summary["levels"].items():
        required = "yes" if row["required"] else "no"
        lines.append(
            f"| {name} | {required} | {row['folds_with_crossings']} | "
            f"{row['crossing_key_instances']} | {row['folds_with_unresolved']} | {row['unresolved_rows']} |"
        )
    return "\n".join(lines)
