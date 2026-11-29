"""Compare every fixture crossing and witness against the independent R output."""

import csv
import json
from pathlib import Path
import sys


def crossings_from_report(receipt):
    return {
        (fold, level, "/".join(item["key"]), witness["role"], witness["first_line"], witness["rows"])
        for fold, entry in receipt["folds"].items()
        for level, result in entry["levels"].items()
        for item in result["crossings"]
        for witness in item["witnesses"]
    }


def main(r_path, report_path):
    with Path(r_path).open(encoding="utf-8", newline="") as source:
        expected = {
            (row["fold"], row["level"], row["key"], row["role"], int(row["first_line"]), int(row["rows"]))
            for row in csv.DictReader(source, delimiter="\t")
        }
    receipt = json.loads(Path(report_path).read_bytes())
    actual = crossings_from_report(receipt)
    if actual != expected or not expected:
        raise SystemExit(f"Reference disagreement. Missing: {expected - actual}. Added: {actual - expected}.")
    print(f"The independent pairwise joins agree on all {len(expected)} crossing witnesses.")


if __name__ == "__main__":
    main(*sys.argv[1:])
