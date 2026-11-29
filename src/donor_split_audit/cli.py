"""Command line entry point for auditing and exact receipt replay."""

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from . import __version__
from .core import AuditError, CELL_SCOPES, LEVELS, Policy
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
    for command in (check, locate):
        command.add_argument("--require", choices=LEVELS, action="append", help="required level, repeatable (default donor)")
        command.add_argument("--cell-scope", choices=CELL_SCOPES, default="sample")
    replay = commands.add_parser("verify", help="replay an audit against the exact export")
    replay.add_argument("export", type=Path)
    replay.add_argument("--report", required=True, type=Path)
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


def run_audit(args):
    policy = Policy(tuple(args.require or ["donor"]), args.cell_scope)
    if args.report.resolve() == args.export.resolve() or (
        args.report.exists() and args.export.exists() and args.report.samefile(args.export)
    ):
        raise AuditError("the report must not overwrite the input")
    report = build_receipt(args.export, policy, counts_only=args.counts_only)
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
    actual = build_receipt(args.export, policy, counts_only=mode == "counts_only")
    if original != render_receipt(actual):
        raise AuditError("the report differs from the canonical replay for this export and policy")
    print(f"Verified {len(actual['folds'])} fold(s): {actual['status']}.")
    return 0


def run_locator(args):
    policy = Policy(tuple(args.require or ["donor"]), args.cell_scope)
    report = build_locator(args.export, policy, from_line=args.from_line, max_rows=args.max_rows)
    print(json.dumps(report, indent=2))
    return 1 if report["unresolved_rows"] else 0


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "audit":
            return run_audit(args)
        if args.command == "verify":
            return verify(args)
        return run_locator(args)
    except (AuditError, OSError) as error:
        print(f"donor-split-audit: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
