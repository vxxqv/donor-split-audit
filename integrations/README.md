# Export partition metadata

These commands write the Donor Split Audit header `fold`, `role`, `study`, `donor`, `sample`, `section`, `cell`, `label` as UTF-8 TSV. Supply a fold and one of `train`, `validation`, or `test` for each exported partition. Run the commands with Python 3.10 or newer. The converters use local metadata files and Python's standard library.

## scTab and CELLxGENE Census observation tables

scTab saves a separate `obs.parquet` for each partition. Its `tech_sample` groups a dataset ID and donor ID. That grouping does not identify a biological sample. The CELLxGENE Census observation schema supplies `dataset_id`, `soma_joinid`, `donor_id` and cell labels. It has no standard biological `sample_id` observation field. Use an explicit map from the same release and organism as the observation export. [Pinned scTab split notebook](https://github.com/theislab/scTab/blob/5ede7f2ba1f9618b86924f2ff587931de18f4ada/notebooks/store_creation/02_create_train_val_test_split.ipynb) · [Census observation schema](https://chanzuckerberg.github.io/cellxgene-census/cellxgene_census_schema.html#cell-metadata-census-obj-census-data-organism-obs-somadataframe)

From an existing scTab `obs.parquet`, export only the audit columns using the Parquet reader in your scTab environment.

```python
from pyarrow.parquet import ParquetFile

columns = ["dataset_id", "soma_joinid", "donor_id", "cell_type"]
source = ParquetFile("val/obs.parquet")
with open("val-obs.tsv", "w", encoding="utf-8", newline="") as out:
    out.write("\t".join(columns) + "\n")
    for batch in source.iter_batches(columns=columns):
        batch.to_pandas().to_csv(out, sep="\t", index=False, header=False, na_rep="")
```

Prepare a `sample-map.tsv` from trusted, release-matched sample metadata. It requires `dataset_id`, `soma_joinid`, `study`, and `sample`. `section` is optional. The `(dataset_id, soma_joinid)` pair must appear exactly once in the map for each exported observation. A map may cover more than one partition. The `study` value declares the scope in which your donor IDs are comparable. Assign the same study to different exports only when their donor namespaces can be compared directly.

```sh
python integrations/export_metadata.py sctab --obs val-obs.tsv --sample-map sample-map.tsv --fold fold-1 --role validation --unknown-donor unknown --unknown-donor pooled --unknown-donor na > validation.tsv
```

For a local Census observation export, use the same adapter. `--label-column cell_type_ontology_term_id` selects ontology labels when exported instead of `cell_type`. The caller controls any `is_primary_data` selection and the adapter preserves the supplied rows. [Census metadata export tutorial](https://chanzuckerberg.github.io/cellxgene-census/notebooks/api_demo/census_query_extract.html)

## SpatialExperiment spot metadata

`SpatialExperiment` stores named observations and `sample_id` in its column metadata. Donor information is study-specific. The original LIBD HumanPilot analysis used `subject` for donor and `sample_name` for sample. Current `spatialLIBD` documentation uses `sample_id`. Choose the documented donor and sample fields for your object. [SpatialExperiment class](https://www.bioconductor.org/packages/release/bioc/vignettes/SpatialExperiment/inst/doc/SpatialExperiment.html) · [HumanPilot donor and sample fields](https://github.com/LieberInstitute/HumanPilot/blob/044446d6bd8fc154aa74f7be62ec67effb1ec376/Analysis/check_metrics.R#L63-L67) · [Current spatialLIBD sample field](https://research.libd.org/spatialLIBD/reference/vis_clus_p.html)

For an existing `SpatialExperiment` object already restricted to the intended partition, export selected `colData` fields and its observation names. This example assumes `subject` is your documented donor field.

```r
meta <- SummarizedExperiment::colData(spe)
stopifnot(all(c("sample_id", "subject") %in% colnames(meta)),
          !is.null(colnames(spe)), length(colnames(spe)) == nrow(meta))
export <- data.frame(sample_id = meta[["sample_id"]], subject = meta[["subject"]],
                     cell_id = colnames(spe))
write.table(export, "spatial-obs.tsv", sep = "\t", row.names = FALSE,
            quote = TRUE, na = "", fileEncoding = "UTF-8")
```

```sh
python integrations/export_metadata.py spatialexperiment --coldata spatial-obs.tsv --study pilot-study --donor-column subject --fold fold-1 --role test > test.tsv
```

Use `--sample-column sample_name` for the legacy field, `--cell-column` for a different observation ID header, and `--section-column` or `--label-column` when those fields are present. The `cell` output holds the literal observation ID, including a spot ID for spot-level data. The same local spot ID in two samples is preserved on both rows.

Both adapters accept a CSV input with `--delimiter comma`. The scTab sample map remains TSV. Pre-existing blank donors stay blank. Use `--unknown-donor` once for each additional exact source token you want to represent as unresolved. The adapter validates mapping uniqueness, required fields, and literal output field limits before emitting any TSV. Repeated input observations remain visible for the audit. The converters preserve spelling and source row order.

## scikit-learn cross-validation

The [worked scikit-learn handoff](sklearn/README.md) exports the actual train and test indices from `KFold` and `GroupKFold` over the same synthetic rows. Replay both audits to see the split that crosses donors and the split with complete, separate donor groups.

## Assemble an audit export

Convert each partition with its original fold and role. Combine the converted files in a fixed order, preserving a single header. This script runs on Windows, macOS, and Linux from the directory with the three canonical TSVs. It keeps the exact converted row bytes and uses one line ending between files.

```python
from pathlib import Path

parts = [Path("train.tsv"), Path("validation.tsv"), Path("test.tsv")]
header = b"fold\trole\tstudy\tdonor\tsample\tsection\tcell\tlabel"
with Path("assignments.tsv").open("xb") as destination:
    destination.write(header + b"\n")
    for part in parts:
        with part.open("rb") as rows:
            if rows.readline().rstrip(b"\r\n") != header:
                raise ValueError(f"Unexpected header in {part}")
            for row in rows:
                destination.write(row.rstrip(b"\r\n") + b"\n")
```

Run `donor-split-audit audit assignments.tsv --report receipt.json`. The receipt's line numbers refer to the assembled TSV. Retain the intermediate exports and their assembly order when publication requires the original partition provenance.

## Validate the adapters

From the repository root, run `python -B -m unittest discover -s integrations -v`. Tests use synthetic rows shaped from the cited scTab/Census schema and SpatialExperiment metadata exports. They verify the literal downstream header, composite map identity, blank donor handling, repeated observations, old and current sample-column names, and errors that emit no partial TSV.
