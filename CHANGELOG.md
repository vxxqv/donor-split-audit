# Changelog

## 0.4.0

- Review fold status, partition coverage, crossing keys and unresolved rows using `summary` in JSON or Markdown.
- Preserve the existing policy, crosswalk and receipt replay rules. Aggregate reports exclude fold names, identifiers and source hashes.

## 0.3.1

- Export a synthetic scikit-learn example that compares row-wise and donor-grouped splits.
- Replay each split against a hash-pinned published wheel in CI and verify the expected donor-overlap witnesses.

## 0.3.0

- Check donor overlap across explicitly linked study exports with `--donor-crosswalk`.
- Record missing and unmapped donor rows separately and replay receipts against both original input files.
- Open version 1 and 2 receipts in the browser viewer and compare a synthetic cross-study example.

## 0.2.0

- Add `locate-unresolved` to find the physical lines and missing fields that leave required identities unresolved. The output includes no identity values.
- Add a paged local example and tests for source fingerprints, missing parent fields, valid inputs with crossings, and malformed files.

## 0.1.0

- Audit and replay exported donor, sample, section, and cell assignments with optional counts-only reports.
