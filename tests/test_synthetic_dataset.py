import hashlib
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import generate_demo_data as demo
from analytics import build_analysis
from review_queue import build_review_queue, older_pending_assessments

LIVE_DATA = ROOT / "data"
EXPANDED = LIVE_DATA / "demo_expanded"
LIVE_FILES = (
    "patients.csv",
    "patients_backup.csv",
    "assessments.csv",
    "professional_reviews.csv",
    "professionals.csv",
)
GENERATED_FILES = LIVE_FILES + ("scenario_manifest.csv", "dataset_summary.json")
NOW = datetime(2026, 11, 30, 12, 0, 0)
HASHES: dict[str, str] = {}


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def setUpModule():
    for name in LIVE_FILES:
        HASHES[f"live:{name}"] = _hash(LIVE_DATA / name)
    for name in GENERATED_FILES:
        HASHES[f"expanded:{name}"] = _hash(EXPANDED / name)


def tearDownModule():
    for name in LIVE_FILES:
        if _hash(LIVE_DATA / name) != HASHES[f"live:{name}"]:
            raise AssertionError(f"Original {name} changed during the synthetic-data tests")
    for name in GENERATED_FILES:
        if _hash(EXPANDED / name) != HASHES[f"expanded:{name}"]:
            raise AssertionError(f"Expanded {name} changed during the synthetic-data tests")


def _files_match(left: Path, right: Path) -> bool:
    return _hash(left) == _hash(right)


class SyntheticDatasetTests(unittest.TestCase):
    def test_generator_refuses_the_original_data_directory(self):
        with self.assertRaises(SystemExit):
            demo.assert_safe_output(LIVE_DATA)

    def test_same_seed_is_byte_reproducible_and_another_seed_keeps_recommendations(self):
        with tempfile.TemporaryDirectory() as first_dir, tempfile.TemporaryDirectory() as second_dir, tempfile.TemporaryDirectory() as other_dir:
            first = Path(first_dir)
            second = Path(second_dir)
            other = Path(other_dir)
            demo.generate(first, seed=demo.SEED)
            demo.generate(second, seed=demo.SEED)
            demo.generate(other, seed=demo.SEED + 1)
            for name in GENERATED_FILES:
                self.assertTrue(_files_match(first / name, second / name), name)
            original_assessments = pd.read_csv(first / "assessments.csv")
            other_assessments = pd.read_csv(other / "assessments.csv")
            original_reviews = pd.read_csv(first / "professional_reviews.csv")
            other_reviews = pd.read_csv(other / "professional_reviews.csv")
            self.assertTrue(original_assessments.equals(other_assessments))
            self.assertTrue(original_reviews["review_action"].equals(other_reviews["review_action"]))
            self.assertFalse(original_reviews["reviewer_id"].equals(other_reviews["reviewer_id"]))

    def test_generated_tables_pass_integrity_replay_and_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            demo.generate(output)
            patients, assessments, reviews, professionals = demo.load_generated(output)
            problems = demo.validate_tables(patients, assessments, reviews, professionals)
            self.assertEqual(problems, [])
            self.assertTrue(_files_match(output / "patients.csv", output / "patients_backup.csv"))

    def test_scenario_coverage_includes_the_named_cases(self):
        manifest = pd.read_csv(EXPANDED / "scenario_manifest.csv")
        required = {
            "R01", "R02", "R03", "R04_LOW", "R04_HIGH", "R04_EDGE_LOW", "R04_EDGE_HIGH",
            "MULTI_R01_R02", "MULTI_R01_R03", "MULTI_R02_R03", "MULTI_R01_R04", "MULTI_R03_R04", "MULTI_R01_R02_R03",
            "RED_MISSING", "CONCERN", "CONCERN_MISSING", "NO_MATCH", "BOUNDARY_50", "BOUNDARY_150", "UNDER12",
            "MISS_HR", "MISS_R01", "MISS_R02", "MISS_R03", "MISS_MULTI", "MISS_CONCERN", "UNASSESSED",
        }
        self.assertTrue(required <= set(manifest["scenario_code"]))
        self.assertIn("accept_then_override", set(manifest["review_plan"].dropna()))
        self.assertIn("override_then_accept", set(manifest["review_plan"].dropna()))
        demos = " ".join(manifest["demo_ids"].fillna("").astype(str))
        for scenario_id in ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10"):
            self.assertIn(scenario_id, demos)

    def test_analytics_queue_filters_and_export_match_independent_counts(self):
        patients, assessments, reviews, _professionals = demo.load_generated(EXPANDED)
        independent = demo.independent_indicators(patients, assessments, reviews, now=NOW)
        observed = build_analysis(patients, assessments, reviews, now=NOW)
        self.assertEqual(observed.registered_patients, independent["registered_patients"])
        self.assertEqual(observed.assessed_patients, independent["assessed_patients"])
        self.assertEqual(observed.total_assessments, independent["total_assessments"])
        self.assertEqual(observed.repeated_patients, independent["repeated_patients"])
        self.assertEqual(observed.reviewed, independent["reviewed"])
        self.assertEqual(observed.pending, independent["pending"])
        self.assertEqual(observed.latest_pending, independent["latest_pending"])
        self.assertEqual(observed.older_pending, independent["older_pending"])
        self.assertEqual(observed.red_count, independent["red"])
        self.assertEqual(observed.referral_count, independent["referral"])
        self.assertEqual(observed.insufficient_count, independent["insufficient"])
        self.assertEqual(observed.multiple_rule_matches, independent["multiple_rule_matches"])
        self.assertEqual(observed.accepted_count, independent["latest_accept"])
        self.assertEqual(observed.override_count, independent["latest_override"])
        self.assertEqual(observed.record_acceptances, independent["record_acceptances"])
        self.assertEqual(observed.record_overrides, independent["record_overrides"])
        self.assertEqual(observed.valid_review_records, independent["valid_review_records"])
        self.assertEqual(observed.missing_assessments, independent["missing_assessments"])
        self.assertEqual(observed.complete_assessments, independent["complete_assessments"])
        self.assertEqual(observed.outside_scope, independent["outside_scope"])
        self.assertEqual(observed.concordance_count, independent["decision_denominator"])
        self.assertEqual(observed.review_intervals_excluded, 0)
        self.assertFalse(observed.small_concordance_sample)
        self.assertTrue(observed.exclusion_frame.empty)
        self.assertEqual(len(build_review_queue(assessments, reviews, NOW)), independent["latest_pending"])
        self.assertEqual(len(older_pending_assessments(assessments, reviews)), independent["older_pending"])

        filter_day = date(2026, 11, 4)
        filtered = build_analysis(patients, assessments, reviews, date_from=filter_day, date_to=filter_day, now=NOW)
        assessment_days = pd.to_datetime(assessments["assessment_time"]).dt.date
        arrival_days = pd.to_datetime(patients["arrival_time"]).dt.date
        self.assertEqual(filtered.total_assessments, int(assessment_days.eq(filter_day).sum()))
        self.assertEqual(filtered.registered_patients, int(arrival_days.eq(filter_day).sum()))
        self.assertEqual(filtered.queue_latest_pending, independent["latest_pending"])

        red_only = build_analysis(patients, assessments, reviews, outcome="Red criterion matched (simulation)", now=NOW)
        self.assertEqual(red_only.total_assessments, independent["red"])
        self.assertEqual(red_only.registered_patients, independent["registered_patients"])
        exported = observed.indicator_table()
        registered = exported.loc[exported["Indicator"].eq("Registered patients")].iloc[0]
        self.assertEqual(str(registered["Value"]), "100")
        self.assertEqual(int(registered["Numerator value"]), independent["registered_patients"])

    def test_reference_date_moves_the_window_without_changing_recommendations(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            summary = demo.generate(output, reference=date(2026, 12, 15))
            assessments = pd.read_csv(output / "assessments.csv")
            default_assessments = pd.read_csv(EXPANDED / "assessments.csv")
            times = pd.to_datetime(assessments["assessment_time"])
            arrivals = pd.to_datetime(pd.read_csv(output / "patients.csv")["arrival_time"])
            self.assertEqual(times.min().date(), date(2026, 11, 16))
            self.assertLessEqual(times.max().date(), date(2026, 12, 15))
            self.assertEqual(arrivals.max().date(), date(2026, 12, 15))
            self.assertTrue(assessments["outcome"].equals(default_assessments["outcome"]))
            self.assertEqual(summary["reference_date"], "2026-12-15")

    def test_committed_expanded_dataset_matches_a_fresh_generation(self):
        with tempfile.TemporaryDirectory() as directory:
            fresh = Path(directory)
            demo.generate(fresh)
            for name in GENERATED_FILES:
                self.assertTrue(_files_match(fresh / name, EXPANDED / name), name)


if __name__ == "__main__":
    unittest.main()
