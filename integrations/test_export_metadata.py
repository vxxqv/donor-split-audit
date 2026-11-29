import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PROGRAM = Path(__file__).with_name("export_metadata.py").resolve()
HEADER = "fold\trole\tstudy\tdonor\tsample\tsection\tcell\tlabel\n"
OBS = "dataset_id\tsoma_joinid\tdonor_id\tcell_type\ttech_sample\n"
MAP = "dataset_id\tsoma_joinid\tstudy\tsample\tsection\n"


class ExportMetadataTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, name, content):
        path = self.root / name
        path.write_text(content, encoding="utf-8", newline="")
        return path

    def run_export(self, *args):
        return subprocess.run(
            [sys.executable, str(PROGRAM), *map(str, args)],
            capture_output=True, encoding="utf-8", check=False,
        )

    def run_sctab(self, obs, mapping, *args):
        return self.run_export(
            "sctab", "--obs", self.write("obs.tsv", obs), "--sample-map", self.write("mapping.tsv", mapping),
            "--fold", "f1", "--role", "validation", *args,
        )

    def test_sctab_maps_dataset_and_observation_without_using_tech_sample(self):
        observed = OBS + "ds-b\t007\td1\tbeta\twrong-tech\nds-a\t007\tunknown\tα\twrong-tech\n"
        mapping = MAP + "ds-a\t007\tstudy-a\ts1\tsection-1\nds-b\t007\tstudy-b\ts2\t\n"
        result = self.run_sctab(observed, mapping, "--unknown-donor", "unknown")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, HEADER +
                         "f1\tvalidation\tstudy-b\td1\ts2\t\t007\tbeta\n" +
                         "f1\tvalidation\tstudy-a\t\ts1\tsection-1\t007\tα\n")

    def test_census_style_variant_accepts_documented_ontology_label_and_optional_section(self):
        observed = "soma_joinid\tdonor_id\tdataset_id\tcell_type_ontology_term_id\tis_primary_data\n" + \
                   "22\tpooled\tds-a\tCL:0000000\tFalse\n"
        mapping = "dataset_id\tsoma_joinid\tstudy\tsample\nds-a\t22\tstudy\ts2\n"
        result = self.run_sctab(observed, mapping, "--label-column", "cell_type_ontology_term_id")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, HEADER + "f1\tvalidation\tstudy\tpooled\ts2\t\t22\tCL:0000000\n")

    def test_missing_map_for_later_observation_emits_no_partial_tsv(self):
        observed = OBS + "ds-a\t1\td1\ta\tA\nds-a\t2\td1\ta\tA\n"
        result = self.run_sctab(observed, MAP + "ds-a\t1\tstudy\ts\t\n")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("obs.tsv:3: no explicit sample mapping", result.stderr)

    def test_duplicate_map_key_is_ambiguous(self):
        observed = OBS + "ds-a\t1\td1\ta\tA\n"
        mapping = MAP + "ds-a\t1\tstudy\ts\t\nds-a\t1\tstudy\tother\t\n"
        result = self.run_sctab(observed, mapping)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("mapping.tsv:3: repeated dataset_id and soma_joinid", result.stderr)

    def test_spatialexperiment_coldata_preserves_same_local_spot_in_two_samples(self):
        path = self.write("coldata.csv", "\ufeffsample_id,subject,cell_id,section_id,cluster\r\n" +
                          's003, d-1 ,spot-1,section-1,"alpha, broad"\r\n' +
                          "s004,NA,spot-1,,\r\n")
        result = self.run_export("spatialexperiment", "--coldata", path, "--delimiter", "comma",
                                 "--study", "spatial-local", "--donor-column", "subject", "--section-column", "section_id",
                                 "--label-column", "cluster", "--fold", "f_sp", "--role", "test", "--unknown-donor", "NA")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, HEADER +
                         "f_sp\ttest\tspatial-local\t d-1 \ts003\tsection-1\tspot-1\talpha, broad\n" +
                         "f_sp\ttest\tspatial-local\t\ts004\t\tspot-1\t\n")

    def test_spatialexperiment_legacy_sample_column_and_optional_fields(self):
        path = self.write("column-data.tsv", "sample_name\tsubject\tspot_id\nS1\tD1\tx\nS1\tD1\tx\n")
        result = self.run_export("spatialexperiment", "--coldata", path, "--sample-column", "sample_name",
                                 "--donor-column", "subject", "--cell-column", "spot_id", "--study", "study",
                                 "--role", "train", "--fold", "f")
        self.assertEqual(result.returncode, 0, result.stderr)
        row = "f\ttrain\tstudy\tD1\tS1\t\tx\t\n"
        self.assertEqual(result.stdout, HEADER + row + row)

    def test_spatialexperiment_never_substitutes_sample_for_missing_donor_column(self):
        path = self.write("no-donor.tsv", "sample_id\tcell_id\nS1\tx\n")
        result = self.run_export("spatialexperiment", "--coldata", path, "--donor-column", "subject",
                                 "--study", "study", "--role", "train", "--fold", "f")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("missing column 'subject'", result.stderr)

    def test_rejects_quoted_control_character_in_a_literal_output_field(self):
        observed = OBS + 'ds-a\t1\td1\t"alpha\tother"\tA\n'
        result = self.run_sctab(observed, MAP + "ds-a\t1\tstudy\ts\t\n")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("cell_type needs a nonblank, single-field literal value", result.stderr)


if __name__ == "__main__":
    unittest.main()
