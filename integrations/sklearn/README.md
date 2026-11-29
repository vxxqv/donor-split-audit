# Audit a scikit-learn split

Six synthetic donors each contribute one observation at three visits. The input has 18 rows ordered by visit. Each observation has its own sample and observation ID, so checking sample or row overlap alone would miss a donor crossing.

The example exports the train and test indices returned by both splitters as Donor Split Audit TSVs. `KFold` holds out consecutive rows by default. `GroupKFold` holds out complete donor groups within each fold. [KFold API](https://scikit-learn.org/1.9/modules/generated/sklearn.model_selection.KFold.html) · [GroupKFold API](https://scikit-learn.org/1.9/modules/generated/sklearn.model_selection.GroupKFold.html)

## Reproduce the comparison

From this checkout, activate a fresh Python 3.11 or newer virtual environment. Install the pinned scikit-learn version and the Donor Split Audit 0.3.0 wheel. The wheel requirement uses the published release SHA-256. [Release checksum manifest](https://github.com/vxxqv/donor-split-audit/releases/download/v0.3.0/SHA256SUMS.txt)

```sh
python -m pip install --only-binary=:all: -r integrations/sklearn/requirements.txt
python -m pip install --require-hashes --no-deps -r integrations/sklearn/requirements-release.txt
python integrations/sklearn/make_assignments.py --output-dir sklearn-splits
```

Run the audits individually. The first intentionally exits `1` and still writes a receipt.

```sh
donor-split-audit audit sklearn-splits/row-wise.tsv --require donor --report sklearn-splits/row-wise.json
donor-split-audit audit sklearn-splits/donor-grouped.tsv --require donor --report sklearn-splits/donor-grouped.json
```

| Export | Result under `--require donor` | Evidence |
| --- | --- | --- |
| `row-wise.tsv` | `blocked`, exit `1` | All six donors cross in each fold. In fold 1, donor `D01` first appears in train on line 2 and in test on line 14. |
| `donor-grouped.tsv` | `eligible`, exit `0` | Each fold has complete donor coverage and no donor crossing. Each observation is in test once across the three folds. |

Replay either receipt with the exact saved TSV. The verifier reads the declared policy from the receipt and exits `0` for both when it reproduces their respective findings.

```sh
donor-split-audit verify sklearn-splits/row-wise.tsv --report sklearn-splits/row-wise.json
donor-split-audit verify sklearn-splits/donor-grouped.tsv --report sklearn-splits/donor-grouped.json
```

To adapt this to your benchmark, export the rows that actually reached training and evaluation, with stable identities from the same source used to declare groups. For multiple studies, give groups the same identity scope as the audit and review any known cross-study links. The example's result covers the declared partition identities only. [Cross-study crosswalk format](../../docs/format.md#explicit-donor-crosswalk)

The integration tests reconstruct per-fold coverage and first source lines from the exported TSVs and check the released CLI's receipts. Run `python -B -m unittest discover -s integrations/sklearn -v` in the same environment.
