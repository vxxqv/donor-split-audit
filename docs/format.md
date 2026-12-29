# Assignment and receipt format

## Aggregate summary

`summary` emits JSON by default. `kind` is `split-summary` and `format_version` is 1. This export does not contain the proof needed by `verify`.

- `status`, `cell_scope`, `fold_count` and `fold_statuses` describe the declared policy and outcome. Blocked takes priority over incomplete within a fold.
- `partitions` reports rows, unlabelled rows and folds present per role. An absent validation partition contributes zero.
- `levels` identifies required levels and counts folds with crossings, folds with unresolved rows, crossing key instances and unresolved rows. A fold may appear in both diagnostic counts. A crossing key counts once per fold even when it appears in all three roles.
- Assignments reused in separate folds count separately. A row unresolved at multiple levels counts at each affected level. Summing across levels can double-count rows.
- Exit 0 means eligible, 1 means blocked or incomplete and 2 indicates an input or command error.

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

All values are compared exactly, including case and leading zeros. The same donor or sample label in different studies represents different keys. Empty fields are the only unresolved marker at this layer. Source-specific placeholders should be normalized during export.

The CLI accepts up to 64 MiB, 250,000 records, 200 folds, 8,192 bytes per line, and 512 characters per field. Large collections can be audited fold by fold. Keep all partitions of each fold together. Use `--counts-only` to reduce receipt size for dense crossings.

## Explicit donor crosswalk

Supply a separate literal TSV with the fields `study`, `donor`, and `canonical_donor` in any order. Every field in a mapping row must be present. Each pair of study and local donor values may appear only once. Give the same canonical value to every local donor key that an authorized source identifies as one donor. The parser uses exact characters and applies the same byte, line, field, and record limits as for assignments. The file may contain just the header when no verified mappings are available.

- With `--donor-crosswalk FILE`, the CLI checks `donor` and `linked_donor` by default. An explicit list of `--require` options sets the required levels, and `--require linked_donor` requires the crosswalk.
- At `linked_donor`, the key consists of just the canonical donor ID. Local donor, sample, section, and cell scopes use the assignment columns as usual.
- Within each present role, `missing_donor_rows` counts blank assignment donors. `unmapped_donor_rows` counts rows that have a local donor but lack a crosswalk entry. Together they equal `unresolved_rows` at the linked level.
- Receipts with a crosswalk use `format_version: 2` and include `donor_crosswalk` with the size, SHA-256 and number of mappings. Replay requires the same crosswalk bytes, including any unused rows. A detailed witness can include the canonical ID. The counts-only version omits it and retains the two input fingerprints, sizes, mapping total and fold-level counts.

The crosswalk is supplied as evidence. Confirm its coverage and correctness before interpreting a pass. A crossing at any required level blocks the fold even if another required level is incomplete. An audit run without a crosswalk keeps the original receipt format.

## Receipt

The receipt records the version, declared policy, fold summaries, and source SHA-256 and byte count. A detailed receipt includes the source basename and for each crossing the resolved key, the first physical line for each present role, and the number of source rows for that role. It also counts unresolved rows, distinct keys, repeated keys and additional same-role rows at each level. Repeated donor and sample keys are expected for many single-cell designs. They do not cause blocking without a crossing.

The report's required levels determine the status.

| Status | Meaning | Audit exit |
| --- | --- | --- |
| `eligible` | Every required level resolved on every row and no crossing was observed at those levels | 0 |
| `blocked` | At least one required level had a crossing | 1 |
| `incomplete` | No crossing was found at a required level, and at least one required identity remained unresolved | 1 |

An input, output, or receipt mismatch returns 2. Verification regenerates and compares the exact canonical receipt. A blocked or incomplete receipt can still verify. A detailed replay needs the same basename, data bytes and policy. Counts-only keeps source size, checksum and aggregated counts. Review those before sharing, especially for small private cohorts. The browser viewer processes loaded files locally.

## Unresolved assignments

`locate-unresolved` prints a separate JSON document with `kind` set to `unresolved-assignments`. Use the audit's crosswalk, `--require`, and `--cell-scope` settings to identify the same unresolved rows. Metadata values, filenames, and fold names are omitted. Source SHA-256 and byte size identify the exact input. With a crosswalk, the locator uses format version 2 and records both input fingerprints. The linked level reports `donor` for a blank donor or `donor_crosswalk_entry` for a donor without a mapping.

- `unresolved_rows` counts all input rows unresolved at one or more required levels. `unresolved_by_level` counts each required level independently, so a row can count toward several levels.
- `locations` contains physical line numbers, including line 1 as the header, and the names of blank fields blocking each required identity. A cell under section scope needs a sample, section, and cell ID.
- `--max-rows` defaults to 100 and caps the page at 1,000 rows. If `next_from_line` is set, pass it to `--from-line` with the same input and policy to get the next page. Totals always cover the whole input.

The command exits `0` if all required identities resolve and `1` if any are unresolved, even when the requested page is empty. An invalid input or invocation exits `2` without a locator report. Run `audit` to check for crossings.
