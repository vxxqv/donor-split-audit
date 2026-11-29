# Independent split check

The bundled example is entirely synthetic. The Python implementation tracks identity occurrences and their first lines as assignments are read. The base R reference uses pairwise relational joins of distinct keys, followed by a join back to the source rows. The verifier compares all resulting crossing witnesses and row counts.

```sh
Rscript --vanilla validation/reference.R examples/assignments.tsv reference.tsv
python validation/check_reference.py reference.tsv site/examples/report.json
```

The reference validates the fixture's declared key scopes. It does not establish that IDs in an unrelated dataset represent the same people or specimens.
