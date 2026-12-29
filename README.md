# Donor Split Audit

[![CI](https://github.com/vxxqv/donor-split-audit/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vxxqv/donor-split-audit/actions/workflows/ci.yml) [![Versioned Zenodo archives](https://zenodo.org/badge/DOI/10.5281/zenodo.24660679.svg)](https://doi.org/10.5281/zenodo.24660679)

Find a donor shared across train and test even when the exported sample and cell IDs differ. Donor Split Audit compares the final assignment table for each fold and records the exact source lines that support every crossing.

[Documentation and browser example](https://vxxqv.github.io/donor-split-audit/) · [Release downloads](https://github.com/vxxqv/donor-split-audit/releases) · [v0.3.0 source archive](https://doi.org/10.5281/zenodo.24664330)

## Install

Python 3.11 or newer. The CLI has no runtime dependencies. Install the tagged source in a virtual environment.

```sh
git clone --branch v0.4.0 --depth 1 https://github.com/vxxqv/donor-split-audit.git
cd donor-split-audit
python -m pip install .
donor-split-audit --version
```

## Get a fold summary

```sh
donor-split-audit summary examples/assignments.tsv --format markdown
```

The example has one eligible fold, one incomplete fold and two blocked folds (exit 1). Omit `--format markdown` for JSON. The [review guide](docs/summary.md) shows how to post counts in CI without listing donor or fold names.

## Run the example

```sh
donor-split-audit audit examples/assignments.tsv --report receipt.json
donor-split-audit verify examples/assignments.tsv --report receipt.json
```

The first command returns **1** and writes the receipt. In the first synthetic fold, train and test both contain donor `D01` in `study-a`, even though no sample or cell crosses. Two other folds show different cases. One uses donor labels repeated in explicitly different studies and passes the donor check. One has unresolved donors and has incomplete coverage. The fourth has an observed section crossing as well as a donor crossing. See the [worked receipt](https://vxxqv.github.io/donor-split-audit/#viewer).

## Audit the files you plan to release

1. Export a UTF-8 TSV assignment file with `fold`, `role`, `study`, `donor`, `sample`, `section`, `cell`, and `label`. Supply stable identifiers and leave unavailable, unknown, or pooled identities blank in the canonical export.
2. Select the levels your benchmark holds out. Repeat `--require` to hold out more than one level. Pick `--cell-scope study`, `sample`, or `section` to reflect how cell IDs were assigned.
3. Inspect the report and keep the exact input bytes to verify it later. Run with `--counts-only` for a version that leaves out fold names, identity keys, filenames, labels, and source row numbers.

```sh
donor-split-audit audit assignments.tsv --require donor --require cell --cell-scope sample --report receipt.json
```

The audit checks intersections among every present partition pair of each fold. It uses the supplied study namespaces for identity comparison. The report describes repeated keys and label composition separately from crossings. Estimating performance inflation requires an independently evaluated benchmark. Review the [format and field boundaries](docs/format.md) before relying on the result.

## Check known donors shared across studies

If a permitted source already links donors across studies, export its study label, local donor ID, and a stable canonical donor ID as a separate TSV. The audit checks both the local and linked donor by default when you supply the crosswalk. A blank donor and a donor with no mapping count as separate coverage gaps.

```sh
donor-split-audit audit examples/cross-study-assignments.tsv --donor-crosswalk examples/donor-crosswalk.tsv --report cross-study.json
donor-split-audit verify examples/cross-study-assignments.tsv --donor-crosswalk examples/donor-crosswalk.tsv --report cross-study.json
```

The synthetic audit returns **1**. One fold shares a linked donor across studies even though its local donor keys are distinct. Another is incomplete because its linkage is unresolved. Verification returns **0** against the original bytes of both files. Detailed results can expose canonical donor IDs and source line numbers. For shared results, start with `--counts-only` and review the remaining counts and input fingerprints. [Crosswalk columns and receipt fields](docs/format.md#explicit-donor-crosswalk)

## Locate unresolved assignments

Use `locate-unresolved` with the same required levels, cell scope, and crosswalk as your audit. The command prints the physical TSV line and the names of missing fields for each matching row. The example finds missing donors on lines 14, 15, and 16.

```sh
donor-split-audit locate-unresolved examples/assignments.tsv --require donor
```

The locator reports missing identities. Use `audit` for crossing checks and the overall split decision. The locator includes no values or filenames. Keep the line numbers local if they could identify private rows. [Locator fields, pagination, and exit codes](docs/format.md#unresolved-assignments)

- [scTab, CELLxGENE Census, and SpatialExperiment export recipes](integrations/README.md)
- [Audit a scikit-learn split from its exported train and test rows](integrations/sklearn/README.md)
- [Independent base R reproduction of the crossing witnesses](validation/README.md)

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

[License](LICENSE) · [Citation](CITATION.cff) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)
