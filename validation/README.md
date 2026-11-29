# Independent split check

The bundled example is entirely synthetic. The Python implementation tracks identity occurrences and their first lines as assignments are read. The base R reference uses pairwise relational joins of distinct keys, followed by a join back to the source rows. The verifier compares all resulting crossing witnesses and row counts.

```sh
Rscript --vanilla validation/reference.R examples/assignments.tsv reference.tsv
python validation/check_reference.py reference.tsv site/examples/report.json
```

The reference validates the fixture's declared key scopes. It does not establish that IDs in an unrelated dataset represent the same people or specimens.

## Cross-study example

The second reference joins the supplied crosswalk on separate study and donor columns, then checks every fold's local and linked donor decisions independently. Its fixtures include a shared donor with distinct local labels, repeated local labels used for separate donors, an unmapped donor, a blank donor, and a local overlap despite incomplete linked-donor coverage.

```sh
python -m pip install .
python validation/check_crosswalk_reference.py
```

This check compares the fold decisions, partition counts, crossing witnesses, and unresolved line numbers. It requires base R and has no R package dependencies.
