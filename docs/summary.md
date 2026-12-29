# Review an assignment export

```sh
donor-split-audit summary examples/review.tsv --format markdown
```

The synthetic review contains two folds. One fold has a donor crossing and an unresolved validation row. Its overall status is blocked. Both problems remain visible in the donor row of the table. Expect exit 1.

```sh
donor-split-audit summary examples/review.tsv --require sample
```

Both folds now pass (exit 0) because the policy asks only about sample IDs. Donor findings remain visible as optional diagnostics. Choose a policy based on the evaluation design before examining results.

## GitHub Actions

After installing the package, append the aggregate table to a job summary. The command keeps its exit code, so blocked or incomplete checks fail the step.

```yaml
- name: Review assignments
  shell: bash
  run: donor-split-audit summary examples/grouped.tsv --format markdown >> "$GITHUB_STEP_SUMMARY"
```

Successful parsing produces only aggregate data on standard output. Counts may still identify small groups. Validation errors on standard error may contain filenames or fold names. Review both before sharing a log. Keep the source and an audit receipt privately if you need exact replay.

[Output fields](format.md#aggregate-summary)
