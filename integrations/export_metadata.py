"""Convert local scTab/Census obs or SpatialExperiment exports into audit TSV."""

import argparse
from contextlib import closing, contextmanager
import csv
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile


OUTPUT_COLUMNS = ("fold", "role", "study", "donor", "sample", "section", "cell", "label")
OBSERVATION_KEY = ("dataset_id", "soma_joinid")
ROLES = ("train", "validation", "test")
MAX_FIELD = 512
MAX_LINE = 8192


class InputError(Exception):
    pass


def require_text(value, column, location, *, optional=False):
    if value == "" and optional:
        return value
    if (not value.strip() or len(value) > MAX_FIELD
            or any(not character.isprintable() for character in value)):
        raise InputError(f"{location}: {column} needs a nonblank, single-field literal value")
    return value


def write_literal_row(out, fields):
    line = "\t".join(fields) + "\n"
    if len(line.encode("utf-8")) > MAX_LINE:
        raise InputError(f"output record exceeds {MAX_LINE} bytes")
    out.write(line)


@contextmanager
def read_rows(path, delimiter, required):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file, delimiter=delimiter, strict=True)
        try:
            header = next(reader, [])
            if not header or any(not name.strip() for name in header) or len(header) != len(set(header)):
                raise InputError(f"{path.name}: header must contain distinct, nonblank names")
            missing = [column for column in required if column not in header]
            if missing:
                raise InputError(f"{path.name}: missing column {missing[0]!r}")

            def rows():
                for fields in reader:
                    location = f"{path.name}:{reader.line_num}"
                    if len(fields) != len(header):
                        raise InputError(f"{location}: expected {len(header)} fields, got {len(fields)}")
                    yield dict(zip(header, fields, strict=True)), location

            yield rows()
        except (UnicodeError, csv.Error) as error:
            raise InputError(f"{path.name}:{reader.line_num}: invalid UTF-8 or delimited text: {error}") from error


def observed_key(row, location):
    return tuple(require_text(row[column], column, location) for column in OBSERVATION_KEY)


def donor_value(value, unknown_donors, location):
    if value in unknown_donors:
        return ""
    return require_text(value, "donor", location, optional=True)


def write_sctab(args, write):
    # Keep the mapping on disk rather than retaining one record per observation
    # in process memory. The source exports themselves are streamed.
    with tempfile.TemporaryDirectory(prefix="donor-observation-map-") as directory:
        path = Path(directory) / "sample-map.sqlite3"
        with closing(sqlite3.connect(path)) as sample_map:
            sample_map.execute(
                "CREATE TABLE mapping (dataset TEXT, observation TEXT, study TEXT, sample TEXT, "
                "section TEXT, PRIMARY KEY(dataset, observation)) WITHOUT ROWID"
            )
            with read_rows(args.sample_map, "\t", (*OBSERVATION_KEY, "study", "sample")) as rows:
                for row, location in rows:
                    key = observed_key(row, location)
                    study = require_text(row["study"], "study", location)
                    sample = require_text(row["sample"], "sample", location)
                    section = require_text(row.get("section", ""), "section", location, optional=True)
                    try:
                        sample_map.execute("INSERT INTO mapping VALUES (?, ?, ?, ?, ?)", (*key, study, sample, section))
                    except sqlite3.IntegrityError as error:
                        raise InputError(f"{location}: repeated dataset_id and soma_joinid in sample map") from error
            sample_map.commit()

            required = (*OBSERVATION_KEY, "donor_id", args.label_column)
            with read_rows(args.obs, args.delimiter, required) as rows:
                for row, location in rows:
                    dataset, observation = observed_key(row, location)
                    mapping = sample_map.execute(
                        "SELECT study, sample, section FROM mapping WHERE dataset = ? AND observation = ?",
                        (dataset, observation),
                    ).fetchone()
                    if mapping is None:
                        raise InputError(f"{location}: no explicit sample mapping for the observation")
                    study, sample, section = mapping
                    donor = donor_value(row["donor_id"], args.unknown_donor, location)
                    label = require_text(row[args.label_column], args.label_column, location, optional=True)
                    write((args.fold, args.role, study, donor, sample, section, observation, label))


def write_spatialexperiment(args, write):
    study = require_text(args.study, "study", "arguments")
    column_roles = (args.sample_column, args.donor_column, args.cell_column, args.section_column, args.label_column)
    required = tuple(column for column in column_roles if column is not None)
    if len(set(required)) != len(required):
        raise InputError("arguments: sample, donor, cell, section and label need separate input columns")
    with read_rows(args.coldata, args.delimiter, required) as rows:
        for row, location in rows:
            sample = require_text(row[args.sample_column], args.sample_column, location)
            donor = donor_value(row[args.donor_column], args.unknown_donor, location)
            cell = require_text(row[args.cell_column], args.cell_column, location)
            section = require_text(row.get(args.section_column, ""), "section", location, optional=True)
            label = require_text(row.get(args.label_column, ""), "label", location, optional=True)
            write((args.fold, args.role, study, donor, sample, section, cell, label))


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    formats = parser.add_subparsers(dest="format", required=True)
    sctab = formats.add_parser("sctab", help="scTab/Census observation export with an explicit sample map")
    sctab.add_argument("--obs", type=Path, required=True)
    sctab.add_argument("--sample-map", type=Path, required=True)
    sctab.add_argument("--label-column", default="cell_type")
    sctab.set_defaults(convert=write_sctab)
    spatial = formats.add_parser("spatialexperiment", help="SpatialExperiment colData export")
    spatial.add_argument("--coldata", type=Path, required=True)
    spatial.add_argument("--study", required=True)
    spatial.add_argument("--donor-column", required=True)
    spatial.add_argument("--sample-column", default="sample_id")
    spatial.add_argument("--cell-column", default="cell_id")
    spatial.add_argument("--section-column")
    spatial.add_argument("--label-column")
    spatial.set_defaults(convert=write_spatialexperiment)
    for adapter in (sctab, spatial):
        adapter.add_argument("--fold", required=True)
        adapter.add_argument("--role", choices=ROLES, required=True)
        adapter.add_argument("--delimiter", choices=("tab", "comma"), default="tab")
        adapter.add_argument("--unknown-donor", action="append", default=[], help="exact donor value to output as blank")
    args = parser.parse_args()
    args.delimiter = {"tab": "\t", "comma": ","}[args.delimiter]
    args.unknown_donor = set(args.unknown_donor)
    return args


def main():
    args = parse_args()
    try:
        require_text(args.fold, "fold", "arguments")
        # Do not emit a partial TSV when a later row or mapping is invalid.
        with tempfile.TemporaryFile(mode="w+t", encoding="utf-8", newline="") as staged:
            write_literal_row(staged, OUTPUT_COLUMNS)
            args.convert(args, lambda fields: write_literal_row(staged, fields))
            staged.seek(0)
            sys.stdout.reconfigure(encoding="utf-8", newline="\n")
            shutil.copyfileobj(staged, sys.stdout)
    except (InputError, OSError, sqlite3.Error) as error:
        print(f"metadata export: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
