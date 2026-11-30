import hashlib
import unittest
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from analytics import NOT_AVAILABLE, build_analysis, dashboard_figures
from record_quality import (
    LABEL_COMPLETE,
    LABEL_MISSING,
    LABEL_NOT_ASSESSABLE,
    classify_missing_information,
    latest_assessments,
    patient_timeline,
    resolve_assessments,
)
from review_queue import build_review_queue, missing_information_status, older_pending_assessments
from storage import ASSESSMENT_COLUMNS, project_registration_summary


ROOT = Path(__file__).resolve().parents[1]
LIVE_DATA = ROOT / "data"
NOW = datetime(2026, 11, 7, 12, 0, 0)
LIVE_HASHES: dict[str, str] = {}


def setUpModule():
    for path in LIVE_DATA.glob("*.csv"):
        LIVE_HASHES[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()


def tearDownModule():
    for path in LIVE_DATA.glob("*.csv"):
        current = hashlib.sha256(path.read_bytes()).hexdigest()
        if current != LIVE_HASHES.get(path.name):
            raise AssertionError(f"{path.name} changed during the consistency tests")


def assessment(**values) -> dict[str, object]:
    record = {column: "" for column in ASSESSMENT_COLUMNS}
    record.update(age=30, outcome="Professional review required", suggested_priority="Professional review required", rule_ids="[]", missing_information="[]", record_status="Awaiting professional review")
    record.update(values)
    return record


def frame(*rows: dict[str, object]) -> pd.DataFrame:
    return pd.DataFrame(rows)


class ResolutionTests(unittest.TestCase):
    def test_identical_duplicates_keep_the_first_row_everywhere(self):
        source = frame(
            assessment(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-01 09:00:00", outcome="Red criterion matched (simulation)"),
            assessment(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-01 09:00:00", outcome="Red criterion matched (simulation)"),
        )
        before = source.copy()
        resolution = resolve_assessments(source)
        analysis = build_analysis(pd.DataFrame(), source, pd.DataFrame(), now=NOW)
        queued = build_review_queue(source, pd.DataFrame(), NOW)
        self.assertEqual(resolution.identical_extra_count, 1)
        self.assertEqual(resolution.resolved["assessment_id"].tolist(), ["MCGH-A-001"])
        self.assertEqual(analysis.total_assessments, 1)
        self.assertEqual(queued["assessment_id"].tolist(), ["MCGH-A-001"])
        self.assertTrue(before.equals(source))
        self.assertTrue(any("repeat an assessment ID" in issue for issue in analysis.issues))

    def test_ambiguous_patient_links_are_excluded_from_every_population(self):
        source = frame(
            assessment(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-01 09:00:00"),
            assessment(assessment_id="MCGH-A-009", patient_id="MCGH-002", assessment_time="2026-11-02 09:00:00"),
            assessment(assessment_id="MCGH-A-009", patient_id="MCGH-003", assessment_time="2026-11-02 10:00:00", outcome="Red criterion matched (simulation)"),
        )
        resolution = resolve_assessments(source)
        analysis = build_analysis(pd.DataFrame(), source, pd.DataFrame(), now=NOW)
        figures = dashboard_figures(pd.DataFrame(), source, pd.DataFrame())
        queued = build_review_queue(source, pd.DataFrame(), NOW)
        current = latest_assessments(source)
        self.assertEqual(resolution.ambiguous_ids, ("MCGH-A-009",))
        self.assertNotIn("MCGH-A-009", analysis.view["assessment_id"].tolist())
        self.assertNotIn("MCGH-A-009", queued["assessment_id"].tolist())
        self.assertNotIn("MCGH-A-009", current["assessment_id"].tolist())
        self.assertEqual(figures["total_assessments"], 3)
        self.assertEqual(figures["all_pending_assessments"], 1)
        self.assertIn("ambiguous", " ".join(analysis.issues))
        self.assertEqual(analysis.exclusion_frame.loc[analysis.exclusion_frame["Exclusion"].eq("Ambiguous assessment IDs"), "Records"].iloc[0], 2)

    def test_conflicting_values_are_not_silently_chosen(self):
        source = frame(
            assessment(assessment_id="MCGH-A-004", patient_id="MCGH-004", assessment_time="2026-11-04 09:00:00", outcome="Professional review required"),
            assessment(assessment_id="MCGH-A-004", patient_id="MCGH-004", assessment_time="2026-11-04 09:00:00", outcome="Insufficient information"),
        )
        self.assertTrue(resolve_assessments(source).resolved.empty)
        self.assertTrue(build_review_queue(source, pd.DataFrame(), NOW).empty)
        self.assertTrue(latest_assessments(source).empty)

    def test_blank_and_malformed_completeness_are_shared(self):
        self.assertEqual(classify_missing_information("[]"), "complete")
        self.assertEqual(classify_missing_information('["Heart rate"]'), "missing")
        self.assertEqual(classify_missing_information(""), "not assessable")
        self.assertEqual(classify_missing_information("not-json"), "not assessable")
        self.assertEqual(missing_information_status("[]"), LABEL_COMPLETE)
        self.assertEqual(missing_information_status('["Heart rate"]'), LABEL_MISSING)
        self.assertEqual(missing_information_status(""), LABEL_NOT_ASSESSABLE)
        self.assertNotEqual(missing_information_status(""), LABEL_COMPLETE)

    def test_filter_does_not_promote_an_older_assessment(self):
        source = frame(
            assessment(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-01 09:00:00", outcome="Red criterion matched (simulation)", suggested_priority="High acuity resuscitation area (simulation)"),
            assessment(assessment_id="MCGH-A-002", patient_id="MCGH-001", assessment_time="2026-11-05 09:00:00", outcome="Insufficient information", suggested_priority="No supported recommendation"),
        )
        filtered = build_analysis(pd.DataFrame(), source, pd.DataFrame(), date_from=date(2026, 11, 1), date_to=date(2026, 11, 1), now=NOW)
        self.assertEqual(filtered.view["assessment_id"].tolist(), ["MCGH-A-001"])
        self.assertEqual(filtered.latest_pending, 0)
        self.assertEqual(filtered.older_pending, 1)
        self.assertEqual(filtered.queue_latest_pending, 1)
        self.assertEqual(build_review_queue(source, pd.DataFrame(), NOW)["assessment_id"].tolist(), ["MCGH-A-002"])
        self.assertEqual(older_pending_assessments(source, pd.DataFrame())["assessment_id"].tolist(), ["MCGH-A-001"])

    def test_concordance_uses_the_latest_decision_once(self):
        source = frame(assessment(
            assessment_id="MCGH-A-004",
            patient_id="MCGH-004",
            assessment_time="2026-11-04 09:00:00",
            outcome="Professional review required",
            suggested_priority="Professional review required",
        ))
        reviews = pd.DataFrame([
            {"assessment_id": "MCGH-A-004", "patient_id": "MCGH-004", "review_time": "2026-11-04 09:20:00", "review_action": "Accept system suggestion", "final_priority": "Professional review required", "review_comment": "First decision"},
            {"assessment_id": "MCGH-A-004", "patient_id": "MCGH-009", "review_time": "2026-11-04 09:25:00", "review_action": "Override suggestion", "final_priority": "High acuity resuscitation area (simulation)", "review_comment": "Wrong patient"},
            {"assessment_id": "MCGH-A-004", "patient_id": "MCGH-004", "review_time": "2026-11-04 09:30:00", "review_action": "Override suggestion", "final_priority": "No supported recommendation", "review_comment": "Later override reason"},
        ])
        analysis = build_analysis(pd.DataFrame(), source, reviews, now=NOW)
        self.assertEqual(analysis.concordance_count, 1)
        self.assertEqual(analysis.accepted_count, 0)
        self.assertEqual(analysis.override_count, 1)
        self.assertEqual(analysis.override_percent, "100.0%")
        self.assertEqual(analysis.record_acceptances, 1)
        self.assertEqual(analysis.record_overrides, 1)
        self.assertEqual(analysis.concordance_ids, ["MCGH-A-004"])
        self.assertEqual(int(analysis.concordance_table["Number of reviewed assessments"].sum()), 1)
        self.assertEqual(analysis.concordance_reasons["recorded_reason"].iloc[0], "Later override reason")
        self.assertTrue(analysis.small_concordance_sample)
        timeline = patient_timeline("MCGH-004", source, reviews)
        self.assertEqual(timeline["record"].tolist(), ["Assessment", "Professional review", "Professional review"])
        self.assertNotIn("Wrong patient", timeline["comment"].tolist())
        self.assertEqual(timeline.loc[timeline["record"].eq("Assessment"), "status"].iloc[0], "Current assessment")

    def test_empty_concordance_is_not_available(self):
        analysis = build_analysis(pd.DataFrame(columns=["patient_id"]), pd.DataFrame(columns=ASSESSMENT_COLUMNS), pd.DataFrame(), now=NOW)
        self.assertEqual(analysis.concordance_count, 0)
        self.assertEqual(analysis.accepted_percent, NOT_AVAILABLE)
        self.assertTrue(analysis.concordance_table.empty)
        self.assertTrue(analysis.exclusion_frame.empty)

    def test_registration_summary_ignores_an_ambiguous_later_row(self):
        patients = pd.DataFrame([{"patient_id": "MCGH-001", "review_status": "Awaiting review", "suggested_priority": "Not assessed"}])
        source = frame(
            assessment(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-01 09:00:00", suggested_priority="Professional review required"),
            assessment(assessment_id="MCGH-A-002", patient_id="MCGH-001", assessment_time="2026-11-02 09:00:00", suggested_priority="High acuity resuscitation area (simulation)"),
            assessment(assessment_id="MCGH-A-002", patient_id="MCGH-009", assessment_time="2026-11-03 09:00:00", suggested_priority="No supported recommendation"),
        )
        summary = project_registration_summary(patients, source, pd.DataFrame())
        self.assertEqual(summary.iloc[0]["suggested_priority"], "Professional review required")
        self.assertEqual(latest_assessments(source)["assessment_id"].tolist(), ["MCGH-A-001"])
