"""Command line entry point for auditing and exact receipt replay."""

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from . import __version__
from .markdown import render_summary
from .summary import build_summary
from .core import AuditError, CELL_SCOPES, CROSSWALK_SCHEMA_VERSION, LEVELS_WITH_CROSSWALK, LINKED_DONOR, Policy
from .exports import MAX_REPORT_BYTES, build_locator, build_receipt, render_receipt


def parser():
    root = argparse.ArgumentParser(prog="donor-split-audit", description=__doc__)
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = root.add_subparsers(dest="command", required=True)
    check = commands.add_parser("audit", help="audit a TSV export and write a JSON receipt")
    check.add_argument("export", type=Path)
    check.add_argument("--report", required=True, type=Path)
    check.add_argument("--counts-only", action="store_true", help="omit identity values, line witnesses, and labels")
    locate = commands.add_parser("locate-unresolved", help="show physical lines and missing identity fields as JSON")
    locate.add_argument("export", type=Path)
    locate.add_argument("--from-line", type=int, default=2, help="first physical line to include (default 2)")
    locate.add_argument("--max-rows", type=int, default=100, help="rows per page (default 100, maximum 1000)")
    summary = commands.add_parser("summary", help="aggregate audit results without row or fold identifiers")
    summary.add_argument("export", type=Path)
    summary.add_argument("--format", choices=("json", "markdown"), default="json")
    for command in (check, locate, summary):
        command.add_argument("--require", choices=LEVELS_WITH_CROSSWALK, action="append",
                             help="required level, repeatable (defaults to donor and linked_donor when a crosswalk is supplied)")
        command.add_argument("--cell-scope", choices=CELL_SCOPES, default="sample")
    replay = commands.add_parser("verify", help="replay an audit against the exact export")
    replay.add_argument("export", type=Path)
    replay.add_argument("--report", required=True, type=Path)
    for command in (check, locate, replay, summary):
        command.add_argument("--donor-crosswalk", type=Path, help="TSV with study, donor, and canonical_donor columns")
    return root


def replace_receipt(destination, rendered):
    path = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temp:
            path = Path(temp.name)
            temp.write(rendered)
        os.replace(path, destination)
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


def declared_policy(args):
    default_levels = ("donor", LINKED_DONOR) if args.donor_crosswalk is not None else ("donor",)
    return Policy(tuple(args.require) if args.require else default_levels, args.cell_scope)


def run_audit(args):
    policy = declared_policy(args)
    for path in (args.export, args.donor_crosswalk):
        if path is not None and (args.report.resolve() == path.resolve() or (
            args.report.exists() and path.exists() and args.report.samefile(path)
        )):
            raise AuditError("the report must not overwrite an input file")
    report = build_receipt(args.export, policy, counts_only=args.counts_only, donor_crosswalk=args.donor_crosswalk)
    replace_receipt(args.report, render_receipt(report))
    print(f"{report['status']}: {len(report['folds'])} fold(s). Receipt: {args.report}")
    return 0 if report["status"] == "eligible" else 1


def verify(args):
    if not args.report.is_file() or args.report.stat().st_size > MAX_REPORT_BYTES:
        raise AuditError("the report must be a file of at most 64 MiB")
    with args.report.open("rb") as source:
        original = source.read(MAX_REPORT_BYTES + 1)
    if len(original) > MAX_REPORT_BYTES:
        raise AuditError("the report exceeds 64 MiB")
    try:
        report = json.loads(original)
        policy_values = report["policy"]
        required_levels = policy_values["required_levels"]
        if not isinstance(required_levels, list) or not all(isinstance(level, str) for level in required_levels):
            raise TypeError("required_levels must be a list of strings")
        policy = Policy(tuple(required_levels), policy_values["cell_scope"])
        mode = report["mode"]
        if mode not in ("counts_only", "detailed"):
            raise AuditError("the report has an unknown mode")
    except (KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError, RecursionError) as error:
        raise AuditError("the report cannot be read as a Donor Split Audit receipt") from error
    uses_crosswalk = report.get("format_version") == CROSSWALK_SCHEMA_VERSION
    if uses_crosswalk and args.donor_crosswalk is None:
        raise AuditError("this receipt requires the original --donor-crosswalk file")
    if not uses_crosswalk and args.donor_crosswalk is not None:
        raise AuditError("this receipt was created without a donor crosswalk")
    actual = build_receipt(args.export, policy, counts_only=mode == "counts_only", donor_crosswalk=args.donor_crosswalk)
    if original != render_receipt(actual):
        raise AuditError("the report differs from the canonical replay for this export and policy")
    print(f"Verified {len(actual['folds'])} fold(s): {actual['status']}.")
    return 0


def run_locator(args):
    policy = declared_policy(args)
    report = build_locator(args.export, policy, from_line=args.from_line, max_rows=args.max_rows,
                           donor_crosswalk=args.donor_crosswalk)
    print(json.dumps(report, indent=2))
    return 1 if report["unresolved_rows"] else 0


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "audit":
            return run_audit(args)
        if args.command == "verify":
            return verify(args)
        if args.command == "summary":
            result = build_summary(args.export, declared_policy(args), donor_crosswalk=args.donor_crosswalk)
            print(render_summary(result) if args.format == "markdown" else json.dumps(result, indent=2))
            return 0 if result["status"] == "eligible" else 1
        return run_locator(args)
    except (AuditError, OSError) as error:
        print(f"donor-split-audit: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
