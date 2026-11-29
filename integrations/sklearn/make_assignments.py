"""Export the indices from two scikit-learn splitters as literal audit TSVs."""

import argparse
import csv
from pathlib import Path

from sklearn.model_selection import GroupKFold, KFold


HEADER = ("fold", "role", "study", "donor", "sample", "section", "cell", "label")
STUDY = "synthetic-repeat"


def synthetic_observations():
    # One observation from each of six synthetic donors at each of three visits.
    # The host table is ordered by visit, as an acquisition export might be.
    return [
        (f"D{donor:02d}", f"D{donor:02d}-V{visit}", f"V{visit}-D{donor:02d}")
        for visit in range(1, 4)
        for donor in range(1, 7)
    ]


def write_assignments(path, observations, folds):
    with path.open("x", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, delimiter="\t", lineterminator="\n")
        writer.writerow(HEADER)
        for fold_number, (train, test) in enumerate(folds, start=1):
            for role, indices in (("train", train), ("test", test)):
                for index in indices:
                    donor, sample, cell = observations[index]
                    writer.writerow((f"fold-{fold_number}", role, STUDY, donor, sample, "", cell, ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="new directory for the two assignment TSVs")
    output = parser.parse_args().output_dir
    observations = synthetic_observations()
    row_indices = range(len(observations))
    donors = [observation[0] for observation in observations]
    try:
        output.mkdir(parents=True)
        write_assignments(output / "row-wise.tsv", observations, KFold(n_splits=3).split(row_indices))
        grouped = GroupKFold(n_splits=3).split(row_indices, groups=donors)
        write_assignments(output / "donor-grouped.tsv", observations, grouped)
    except OSError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
