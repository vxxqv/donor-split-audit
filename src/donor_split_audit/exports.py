"""Read literal TSV export records and produce a replayable receipt."""

from hashlib import sha256
import json
from pathlib import Path

from .core import AuditError, COLUMNS, ROLES, SplitRow, audit, locate_unresolved

MAX_BYTES = 64 * 1024 * 1024
MAX_RECORDS = 250_000
MAX_LINE = 8192
MAX_FOLDS = 200
MAX_FIELD = 512
MAX_REPORT_BYTES = 64 * 1024 * 1024


def checked_tokens(raw, line):
    try:
        tokens = raw.removesuffix(b"\n").removesuffix(b"\r").decode(
            "utf-8-sig" if line == 1 else "utf-8"
        ).split("\t")
    except UnicodeDecodeError as error:
        raise AuditError(f"line {line} is not valid UTF-8") from error
    if len(tokens) != len(COLUMNS):
        raise AuditError(f"line {line} must have exactly {len(COLUMNS)} tab-separated fields")
    for token in tokens:
        if len(token) > MAX_FIELD or any(not char.isprintable() for char in token):
            raise AuditError(f"line {line} contains an oversized field or a nonprinting character")
        if token and token.isspace():
            raise AuditError(f"line {line} has a whitespace-only field; use an empty field for missing values")
    return tokens


def read_rows(source, digest, byte_count):
    indices = {}
    folds = set()
    line = 0
    while raw := source.readline(MAX_LINE + 1):
        line += 1
        byte_count[0] += len(raw)
        if byte_count[0] > MAX_BYTES:
            raise AuditError(f"the export exceeds {MAX_BYTES // (1024 * 1024)} MiB")
        if len(raw) > MAX_LINE:
            raise AuditError(f"line {line} exceeds {MAX_LINE} bytes")
        if line > MAX_RECORDS + 1:
            raise AuditError(f"the export exceeds {MAX_RECORDS:,} data rows")
        digest.update(raw)
        fields = checked_tokens(raw, line)
        if line == 1:
            if set(fields) != set(COLUMNS):
                raise AuditError("the header must include fold, role, study, donor, sample, section, cell, label")
            indices = {name: fields.index(name) for name in COLUMNS}
            continue
        values = {name: fields[index] for name, index in indices.items()}
        if not values["fold"] or not values["study"]:
            raise AuditError(f"line {line} requires a fold and study namespace")
        if values["role"] not in ROLES:
            raise AuditError(f"line {line} has a role outside train, validation, and test")
        folds.add(values["fold"])
        if len(folds) > MAX_FOLDS:
            raise AuditError(f"the export exceeds {MAX_FOLDS} folds")
        yield SplitRow(line=line, **values)


def build_receipt(path, policy, *, counts_only=False):
    """Audit bytes from one stable open file and record their digest."""
    receipt = read_export(path, lambda rows: audit(rows, policy, counts_only=counts_only))
    if not counts_only:
        receipt["source"]["filename"] = Path(path).name
    return receipt


def build_locator(path, policy, *, from_line, max_rows):
    """Locate unresolved identities in the same validated export used by the auditor."""
    if not 2 <= from_line <= MAX_RECORDS + 1:
        raise AuditError(f"--from-line must be between 2 and {MAX_RECORDS + 1}")
    if not 1 <= max_rows <= 1000:
        raise AuditError("--max-rows must be between 1 and 1000")
    return read_export(path, lambda rows: locate_unresolved(rows, policy, from_line=from_line, max_rows=max_rows))


def read_export(path, analyze):
    path = Path(path)
    if not path.is_file():
        raise AuditError("the input must be a regular TSV file")
    if path.stat().st_size > MAX_BYTES:
        raise AuditError(f"the export exceeds {MAX_BYTES // (1024 * 1024)} MiB")
    digest = sha256()
    byte_count = [0]
    with path.open("rb") as source:
        report = analyze(read_rows(source, digest, byte_count))
    report["source"] = {"sha256": digest.hexdigest(), "bytes": byte_count[0]}
    return report


def render_receipt(receipt):
    rendered = (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(rendered) > MAX_REPORT_BYTES:
        raise AuditError("the detailed receipt exceeds 64 MiB. Run with --counts-only or scope the input")
    return rendered
