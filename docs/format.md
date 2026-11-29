# Assignment and receipt format

## Literal assignments

The first physical line contains the eight named fields below, in any order. Separate fields with literal tabs. The parser accepts UTF-8, an optional leading byte-order mark, and LF or CRLF. It accepts a final data line without a line ending. Each record has exactly eight fields, including any trailing empty fields. Use single-line printable values without embedded tabs. Use an empty field instead of a whitespace-only field. Other spaces and quotation marks are literal characters.

| Field | Rule |
| --- | --- |
| `fold` | Required. Compare roles only within the same fold. Every fold must contain train and test. |
| `role` | Required. Exactly `train`, `validation`, or `test`. |
| `study` | Required. The namespace in which supplied donor and sample IDs are comparable. |
| `donor` | Optional. Donor keys consist of study and donor. Use an empty field for missing, unknown, pooled, or untrusted donor labels. |
| `sample` | Optional. Sample keys consist of study and sample. Provide study-unique, stable sample identifiers. |
| `section` | Optional. Section keys consist of study, sample, and section. A missing sample prevents section resolution. |
| `cell` | Optional. Choose a study, sample, or section parent with `--cell-scope`. Sample is the default. A missing parent makes that cell key unresolved. |
| `label` | Optional. A descriptive class counted by row. It is not used to decide whether identities cross. |

All values are compared exactly, including case and leading zeros. The same donor or sample label in different studies represents different keys. If identities are actually comparable across study exports, resolve them using a documented permitted crosswalk before preparing the TSV. Empty fields are the only unresolved marker at this layer. Source-specific placeholders should be normalized during export.

V0.1 accepts up to 64 MiB, 250,000 records, 200 folds, 8,192 bytes per line, and 512 characters per field. Large collections can be audited fold by fold. Keep all partitions of each fold together. Use `--counts-only` to reduce receipt size for dense crossings.

## Receipt

The receipt records the version, declared policy, fold summaries, and source SHA-256 and byte count. A detailed receipt includes the source basename and for each crossing the resolved key, the first physical line for each present role, and the number of source rows for that role. It also counts unresolved rows, distinct keys, repeated keys and additional same-role rows at each level. Repeated donor and sample keys are expected for many single-cell designs. They do not cause blocking without a crossing.

The report's required levels determine the status.

| Status | Meaning | Audit exit |
| --- | --- | --- |
| `eligible` | Every required level resolved on every row and no crossing was observed at those levels | 0 |
| `blocked` | At least one required level had a crossing | 1 |
| `incomplete` | No crossing was found at a required level, and at least one required identity remained unresolved | 1 |

An input, output, or receipt mismatch returns 2. Verification regenerates and compares the exact canonical receipt. A blocked or incomplete receipt can still verify. A detailed replay needs the same basename, data bytes and policy. Counts-only keeps source size, checksum and aggregated counts. Review those before sharing, especially for small private cohorts. The browser viewer processes loaded files locally.
