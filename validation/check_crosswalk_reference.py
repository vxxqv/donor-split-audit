"""Run the bundled base R cross-check against the installed Donor Split Audit."""

import argparse
from collections import defaultdict
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


VALIDATION = Path(__file__).resolve().parent
ROOT = VALIDATION.parent
EXPORT = VALIDATION / "crosswalk" / "assignments.tsv"
CROSSWALK = VALIDATION / "crosswalk" / "crosswalk.tsv"
COUNT_FIELDS = (
    "resolved_rows", "unresolved_rows", "distinct_keys", "repeated_keys",
    "additional_rows_for_repeated_keys", "missing_donor_rows", "unmapped_donor_rows",
)


def require_equal(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: expected {expected!r}, got {actual!r}")


def table(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def invoke(command, *, code=0, error=None):
    env = {**os.environ, "LC_ALL": "C", "PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(
        [str(part) for part in command], cwd=ROOT, env=env, encoding="utf-8",
        capture_output=True, check=False, timeout=60,
    )
    if result.returncode != code or (error is not None and error not in result.stderr):
        raise ValueError(
            f"{' '.join(map(str, command))}: expected exit {code}"
            f"{' with ' + error if error else ''}, got {result.returncode}. "
            f"{result.stderr.strip() or result.stdout.strip()}"
        )
    return result.stdout


def cli(*args, code=0, error=None):
    return invoke([sys.executable, "-m", "donor_split_audit.cli", *args], code=code, error=error)


def compare_folds(output, report, redacted, legacy):
    expected = table(output / "folds.tsv")
    names = [row["fold"] for row in expected]
    display_names = [f"fold-{index}" for index in range(1, len(names) + 1)]
    require_equal("detailed fold names", list(report["folds"]), names)
    require_equal("legacy fold names", list(legacy["folds"]), names)
    require_equal("counts-only fold names", list(redacted["folds"]), display_names)
    active = report["folds"]
    counts = dict(zip(names, redacted["folds"].values(), strict=True))
    for row in expected:
        fold = row["fold"]
        require_equal(f"{fold} status", active[fold]["status"], row["status"])
        require_equal(f"{fold} counts-only status", counts[fold]["status"], row["status"])
        baseline = legacy["folds"][fold]
        require_equal(f"{fold} legacy status", baseline["status"], row["legacy_status"])
        original_levels = {name: body for name, body in active[fold]["levels"].items()
                           if name != "linked_donor"}
        require_equal(f"{fold} local levels", original_levels, baseline["levels"])
        require_equal(f"{fold} partition labels", active[fold]["partitions"], baseline["partitions"])
        for partition in counts[fold]["partitions"].values():
            require_equal(f"{fold} counts-only label redaction", "label_row_counts" in partition, False)
    return active, counts


def compare_counts(output, active, counts):
    for row in table(output / "levels.tsv"):
        fold, level = row["fold"], row["level"]
        for report in (active, counts):
            entry = report[fold]["levels"][level]
            require_equal(f"{fold}/{level} status", entry["status"], row["status"])
            require_equal(f"{fold}/{level} crossings", entry["crossing_keys"], int(row["crossing_keys"]))
        require_equal(f"{fold}/{level} crossing redaction", "crossings" in counts[fold]["levels"][level], False)
    partitions = table(output / "partitions.tsv")
    for row in partitions:
        fold, level, role = row["fold"], row["level"], row["role"]
        expected = {key: int(row[key]) for key in COUNT_FIELDS if row[key] != ""}
        for report in (active, counts):
            actual = report[fold]["levels"][level]["partitions"][role]
            require_equal(f"{fold}/{level}/{role} counts", actual, expected)
    return len(partitions)


def compare_crossings(output, active):
    expected = defaultdict(list)
    for row in table(output / "witnesses.tsv"):
        expected[(row["fold"], row["level"], row["identity"])].append({
            "role": row["role"], "first_line": int(row["first_line"]), "rows": int(row["rows"]),
        })
    observed = {
        (fold, level, "|".join(item["key"])): item["witnesses"]
        for fold, report in active.items() for level, entry in report["levels"].items()
        for item in entry["crossings"]
    }
    require_equal("crossing identities and witnesses", observed, dict(expected))
    return sum(map(len, expected.values()))


def compare_locator(output, link, proof):
    fields = defaultdict(dict)
    totals = defaultdict(int)
    for row in table(output / "locations.tsv"):
        fields[int(row["line"])][row["level"]] = [row["missing"]]
        totals[row["level"]] += 1
    expected = [{"line": line, "missing_fields": value} for line, value in sorted(fields.items())]
    locator = json.loads(cli("locate-unresolved", EXPORT, *link, code=1))
    require_equal("locator lines and reasons", locator["locations"], expected)
    require_equal("locator crosswalk proof", locator["donor_crosswalk"], proof)
    require_equal("locator total", locator["unresolved_rows"], len(expected))
    require_equal("locator totals by level", locator["unresolved_by_level"], dict(totals))
    first = json.loads(cli("locate-unresolved", EXPORT, *link, "--max-rows", 2, code=1))
    second = json.loads(cli("locate-unresolved", EXPORT, *link,
                            "--from-line", first["next_from_line"], code=1))
    require_equal("paginated locator lines", first["locations"] + second["locations"], expected)
    require_equal("last locator page", second["next_from_line"], None)
    require_equal("last locator page totals", second["unresolved_by_level"], dict(totals))
    return len(expected)


def validate(output, rscript):
    invoke([rscript, "--vanilla", VALIDATION / "crosswalk_reference.R", EXPORT, CROSSWALK, output])
    named, redacted, baseline = [output / f"{name}.json" for name in ("detailed", "counts", "legacy")]
    link = ("--donor-crosswalk", CROSSWALK)
    cli("audit", EXPORT, "--report", named, *link, code=1)
    cli("audit", EXPORT, "--report", redacted, "--counts-only", *link, code=1)
    cli("audit", EXPORT, "--report", baseline, code=1)
    report, counts, legacy = [json.loads(path.read_bytes()) for path in (named, redacted, baseline)]
    require_equal("report versions", [item["format_version"] for item in (report, counts, legacy)], [2, 2, 1])
    require_equal("report statuses", [item["status"] for item in (report, counts, legacy)], ["blocked"] * 3)
    require_equal("linked default policy", report["policy"]["required_levels"], ["donor", "linked_donor"])
    alias_bytes = CROSSWALK.read_bytes()
    proof = {"sha256": sha256(alias_bytes).hexdigest(), "bytes": len(alias_bytes),
             "entries": len(table(CROSSWALK))}
    require_equal("detailed crosswalk proof", report["donor_crosswalk"], proof)
    require_equal("counts-only crosswalk proof", counts["donor_crosswalk"], proof)
    require_equal("legacy crosswalk absence", "donor_crosswalk" in legacy, False)
    require_equal("counts-only basename redaction", "filename" in counts["source"], False)
    active, masked = compare_folds(output, report, counts, legacy)
    partition_count = compare_counts(output, active, masked)
    witness_count = compare_crossings(output, active)
    locator_count = compare_locator(output, link, proof)

    cli("verify", EXPORT, "--report", named, *link)
    cli("verify", EXPORT, "--report", redacted, *link)
    cli("verify", EXPORT, "--report", baseline)
    cli("verify", EXPORT, "--report", named, code=2, error="requires the original")
    revised = output / "revised-crosswalk.tsv"
    revised.write_bytes(alias_bytes.replace(b"unused-key", b"unused-key-edited"))
    cli("verify", EXPORT, "--report", named, "--donor-crosswalk", revised,
        code=2, error="differs from the canonical replay")
    cli("audit", EXPORT, "--report", output / "invalid.json", "--require", "linked_donor",
        code=2, error="requires a donor crosswalk")
    require_equal("invalid policy produced a receipt", (output / "invalid.json").exists(), False)
    print(f"Base R agrees on {len(active)} folds, {partition_count} partition counts, "
          f"{witness_count} crossing witnesses, and {locator_count} unresolved lines.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rscript", default="Rscript", help="Rscript executable (default: Rscript on PATH)")
    args = parser.parse_args()
    try:
        with TemporaryDirectory(prefix="donor-crosswalk-reference-") as work:
            validate(Path(work), args.rscript)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        raise SystemExit(f"Crosswalk reference failed: {error}") from None


if __name__ == "__main__":
    main()
