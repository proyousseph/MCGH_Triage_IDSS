import hashlib
import shutil
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from analytics import (
    NOT_AVAILABLE,
    build_analysis,
    dashboard_figures,
    operational_insights,
)
from review_queue import build_review_queue
from storage import (
    ASSESSMENT_COLUMNS,
    PROFESSIONAL_COLUMNS,
    REGISTRATION_COLUMNS,
    REVIEW_COLUMNS,
    project_registration_summary,
    save_table,
)


ROOT = Path(__file__).resolve().parents[1]
LIVE_DATA = ROOT / "data"
NOW = datetime(2026, 11, 7, 12, 0, 0)
RED = "Red criterion matched (simulation)"
REFERRAL = "Professional review required"
INSUFFICIENT = "Insufficient information"
HIGH = "High acuity resuscitation area (simulation)"
LIVE_HASHES: dict[str, str] = {}


def setUpModule():
    for path in LIVE_DATA.glob("*.csv"):
        LIVE_HASHES[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()


def tearDownModule():
    for path in LIVE_DATA.glob("*.csv"):
        current = hashlib.sha256(path.read_bytes()).hexdigest()
        if current != LIVE_HASHES.get(path.name):
            raise AssertionError(f"{path.name} changed during the analytics tests")


def patients(*rows: dict[str, object]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def assessment(**values) -> dict[str, object]:
    values.setdefault("age", 30)
    values.setdefault("unresponsive", "No")
    values.setdefault("stridor", "No")
    values.setdefault("heavy_bleeding", "No")
    values.setdefault("heart_rate", 80)
    values.setdefault("clinical_concern", "No")
    values.setdefault("rule_ids", "[]")
    values.setdefault("explanation", "[]")
    values.setdefault("missing_information", "[]")
    values.setdefault("source_section", "Step 1")
    values.setdefault("record_status", "Awaiting professional review")
    return values


def review(assessment_id: str, patient_id: str, **values) -> dict[str, object]:
    values.setdefault("review_action", "Accept system suggestion")
    values.setdefault("original_outcome", REFERRAL)
    values.setdefault("original_priority", REFERRAL)
    values.setdefault("final_priority", values["original_priority"])
    values.setdefault("review_comment", "Simulated review")
    return {"assessment_id": assessment_id, "patient_id": patient_id, **values}


def known_tables() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Controlled rows with counts that can be checked by hand."""
    registration_rows = patients(
        {"patient_id": "MCGH-001", "age": 30, "presenting_concern": "No assessment", "arrival_time": "2026-11-01 08:00:00", "review_status": "Awaiting review", "suggested_priority": "Not assessed"},
        {"patient_id": "MCGH-002", "age": 40, "presenting_concern": "One assessment", "arrival_time": "2026-11-02 08:00:00", "review_status": "Awaiting review", "suggested_priority": "Not assessed"},
        {"patient_id": "MCGH-003", "age": 22, "presenting_concern": "Repeated assessments", "arrival_time": "2026-11-03 08:00:00", "review_status": "Awaiting review", "suggested_priority": "Not assessed"},
        {"patient_id": "MCGH-004", "age": 10, "presenting_concern": "Outside adult chart", "arrival_time": "2026-11-04 08:00:00", "review_status": "Awaiting review", "suggested_priority": "Not assessed"},
        {"patient_id": "MCGH-005", "age": 50, "presenting_concern": "Pending red criterion", "arrival_time": "2026-11-05 08:00:00", "review_status": "Awaiting review", "suggested_priority": "Not assessed"},
        {"patient_id": "MCGH-006", "age": 33, "presenting_concern": "Malformed record", "arrival_time": "2026-11-06 08:00:00", "review_status": "Awaiting review", "suggested_priority": "Not assessed"},
        {"patient_id": "MCGH-007", "age": 44, "presenting_concern": "Negative interval", "arrival_time": "2026-11-06 09:00:00", "review_status": "Awaiting review", "suggested_priority": "Not assessed"},
    )
    assessment_rows = pd.DataFrame([
        assessment(assessment_id="MCGH-A-001", patient_id="MCGH-002", assessment_time="2026-11-02 09:00:00", outcome=RED, suggested_priority=HIGH, rule_ids='["R01", "R02"]', missing_information="[]"),
        assessment(assessment_id="MCGH-A-002", patient_id="MCGH-003", assessment_time="2026-11-03 09:00:00", outcome=REFERRAL, suggested_priority=REFERRAL, missing_information='["Heart rate"]'),
        assessment(assessment_id="MCGH-A-003", patient_id="MCGH-003", assessment_time="2026-11-03 12:00:00", outcome=INSUFFICIENT, suggested_priority="No supported recommendation", missing_information='["Unresponsive", "Stridor"]'),
        assessment(assessment_id="MCGH-A-004", patient_id="MCGH-004", assessment_time="2026-11-04 09:00:00", age=10, outcome=REFERRAL, suggested_priority=REFERRAL, missing_information="[]", source_section="Chart scope"),
        assessment(assessment_id="MCGH-A-005", patient_id="MCGH-005", assessment_time="2026-11-05 09:00:00", outcome=RED, suggested_priority=HIGH, rule_ids='["R01"]', missing_information="[]"),
        assessment(assessment_id="MCGH-A-006", patient_id="MCGH-006", assessment_time="not-a-time", outcome=RED, suggested_priority=HIGH, rule_ids="not-json", missing_information="not-json"),
        assessment(assessment_id="MCGH-A-007", patient_id="MCGH-007", assessment_time="2026-11-06 12:00:00", outcome=REFERRAL, suggested_priority=REFERRAL, missing_information="[]"),
    ])
    review_rows = pd.DataFrame([
        review("MCGH-A-001", "MCGH-002", review_id="MCGH-R-001", review_time="2026-11-02 10:00:00", original_outcome=RED, original_priority=HIGH, final_priority=HIGH),
        review("MCGH-A-004", "MCGH-004", review_id="MCGH-R-002", review_time="2026-11-04 09:20:00", review_action="Accept system suggestion"),
        review("MCGH-A-004", "MCGH-004", review_id="MCGH-R-003", review_time="2026-11-04 09:30:00", review_action="Override suggestion", final_priority=REFERRAL),
        review("MCGH-A-004", "MCGH-009", review_id="MCGH-R-004", review_time="2026-11-04 09:40:00", review_action="Accept system suggestion"),
        review("MCGH-A-007", "MCGH-007", review_id="MCGH-R-005", review_time="2026-11-06 11:00:00"),
    ])
    return registration_rows, assessment_rows, review_rows


class AnalyticsPopulationTests(unittest.TestCase):
    def setUp(self):
        self.patients, self.assessments, self.reviews = known_tables()
        self.analysis = build_analysis(self.patients, self.assessments, self.reviews, now=NOW)

    def test_valid_review_requires_both_identifiers(self):
        figures = dashboard_figures(self.patients, self.assessments, self.reviews)
        self.assertEqual(figures["reviewed_assessments"], 3)
        self.assertEqual(figures["all_pending_assessments"], 4)
        mismatched = self.reviews[self.reviews["patient_id"].eq("MCGH-009")]
        self.assertEqual(dashboard_figures(self.patients, self.assessments, mismatched)["reviewed_assessments"], 0)
        summary = project_registration_summary(self.patients, self.assessments, mismatched)
        self.assertTrue(summary["review_status"].eq("Awaiting review").all())

    def test_patient_and_assessment_counts(self):
        self.assertEqual(self.analysis.registered_patients, 7)
        self.assertEqual(self.analysis.assessed_patients, 6)
        self.assertEqual(self.analysis.total_assessments, 7)
        self.assertEqual(self.analysis.repeated_patients, 1)
        self.assertEqual(self.analysis.average_assessments, "1.17")

    def test_queue_and_pending_populations_agree_before_filters(self):
        self.assertEqual(self.analysis.latest_pending, len(build_review_queue(self.assessments, self.reviews, NOW)))
        self.assertEqual(self.analysis.queue_latest_pending, 3)
        self.assertEqual(self.analysis.pending, 4)
        self.assertEqual(self.analysis.older_pending, 1)
        self.assertEqual(self.analysis.reviewed, 3)
        self.assertEqual(dashboard_figures(self.patients, self.assessments, self.reviews)["latest_pending_assessments"], 3)
        self.assertEqual(dashboard_figures(self.patients, self.assessments, self.reviews)["older_pending_assessments"], 1)

    def test_completion_acceptance_and_multiple_reviews(self):
        self.assertEqual(self.analysis.completion_rate, "42.9%")
        self.assertEqual(self.analysis.valid_review_records, 4)
        self.assertEqual(self.analysis.accepted_count, 2)
        self.assertEqual(self.analysis.accepted_percent, "66.7%")
        self.assertEqual(self.analysis.override_count, 1)
        self.assertEqual(self.analysis.override_percent, "33.3%")
        self.assertEqual(self.analysis.record_acceptances, 3)
        self.assertEqual(self.analysis.record_overrides, 1)
        reviewed = self.analysis.view[self.analysis.view["assessment_id"].eq("MCGH-A-004")]
        self.assertEqual(int(reviewed["review_record_count"].iloc[0]), 2)
        self.assertEqual(reviewed["latest_action"].iloc[0], "Override suggestion")

    def test_rule_frequency_and_overlap(self):
        frequencies = dict(zip(self.analysis.rule_frame["rule_id"], self.analysis.rule_frame["assessments"]))
        self.assertEqual(frequencies, {"R01": 2, "R02": 1})
        self.assertEqual(self.analysis.multiple_rule_matches, 1)
        self.assertGreater(sum(frequencies.values()), self.analysis.multiple_rule_matches)

    def test_missing_information_and_out_of_scope_observations(self):
        self.assertEqual(self.analysis.missing_assessments, 2)
        self.assertEqual(self.analysis.missing_denominator, 6)
        self.assertEqual(self.analysis.missing_rate, "33.3%")
        self.assertEqual(self.analysis.complete_assessments, 4)
        frequencies = dict(zip(self.analysis.missing_frame["observation"], self.analysis.missing_frame["assessments"]))
        self.assertEqual(frequencies, {"Heart rate": 1, "Stridor": 1, "Unresponsive": 1})
        self.assertNotIn("Clinical concern", frequencies)

    def test_administrative_intervals_exclude_invalid_records(self):
        self.assertEqual(self.analysis.median_review, "40 min")
        self.assertEqual(self.analysis.mean_review, "40 min")
        self.assertEqual(self.analysis.review_intervals_included, 2)
        self.assertEqual(self.analysis.review_intervals_excluded, 1)
        self.assertEqual(self.analysis.median_pending, "4 d 0 h")
        self.assertEqual(self.analysis.pending_intervals_included, 3)
        self.assertEqual(self.analysis.pending_intervals_excluded, 1)
        self.assertTrue(any("malformed" in issue for issue in self.analysis.issues))
        self.assertTrue(any("not in the assessment history" in issue for issue in self.analysis.issues))

    def test_filters_keep_their_documented_populations(self):
        by_outcome = build_analysis(self.patients, self.assessments, self.reviews, outcome=RED, now=NOW)
        self.assertEqual(by_outcome.registered_patients, 7)
        self.assertEqual(by_outcome.total_assessments, 3)
        self.assertEqual(by_outcome.red_percent, "100.0%")
        self.assertEqual(by_outcome.latest_pending, 2)
        self.assertEqual(by_outcome.queue_latest_pending, 3)
        by_date = build_analysis(self.patients, self.assessments, self.reviews, date_from=date(2026, 11, 3), date_to=date(2026, 11, 3), now=NOW)
        self.assertEqual(by_date.registered_patients, 1)
        self.assertEqual(by_date.total_assessments, 2)
        self.assertEqual(by_date.older_pending, 1)
        by_status = build_analysis(self.patients, self.assessments, self.reviews, review_status="Reviewed", now=NOW)
        self.assertEqual(by_status.total_assessments, 3)
        self.assertEqual(by_status.pending, 0)
        self.assertEqual(by_status.completion_rate, "100.0%")
        by_rule = build_analysis(self.patients, self.assessments, self.reviews, rule_id="R01", now=NOW)
        self.assertEqual(sorted(by_rule.view["assessment_id"]), ["MCGH-A-001", "MCGH-A-005"])
        self.assertEqual(int(by_rule.rule_frame.loc[by_rule.rule_frame["rule_id"].eq("R02"), "assessments"].iloc[0]), 1)

    def test_zero_denominators_and_empty_tables(self):
        no_decisions = build_analysis(self.patients, self.assessments, self.reviews, review_status="Awaiting review", now=NOW)
        self.assertEqual(no_decisions.accepted_percent, NOT_AVAILABLE)
        self.assertEqual(no_decisions.override_percent, NOT_AVAILABLE)
        empty = build_analysis(
            pd.DataFrame(columns=REGISTRATION_COLUMNS),
            pd.DataFrame(columns=ASSESSMENT_COLUMNS),
            pd.DataFrame(columns=REVIEW_COLUMNS),
            now=NOW,
        )
        self.assertEqual(empty.registered_patients, 0)
        self.assertEqual(empty.total_assessments, 0)
        self.assertEqual(empty.completion_rate, NOT_AVAILABLE)
        self.assertEqual(empty.missing_rate, NOT_AVAILABLE)
        self.assertEqual(empty.average_assessments, NOT_AVAILABLE)
        self.assertEqual(operational_insights(empty), ["No simulated registrations or assessments are stored."])
        self.assertFalse(empty.issues)

    def test_duplicate_assessment_is_reported_and_not_rewritten(self):
        duplicated = pd.concat([self.assessments, self.assessments.iloc[[0]]], ignore_index=True)
        before = duplicated.copy()
        analysis = build_analysis(self.patients, duplicated, self.reviews, now=NOW)
        self.assertEqual(analysis.total_assessments, 7)
        self.assertTrue(any("repeat an assessment ID" in issue for issue in analysis.issues))
        self.assertTrue(before.equals(duplicated))

    def test_exports_match_the_calculated_view(self):
        summary = self.analysis.indicator_table()
        completion = summary[summary["Indicator"].eq("Assessment review completion rate")].iloc[0]
        self.assertEqual(completion["Value"], "42.9%")
        self.assertEqual(completion["Numerator value"], 3)
        self.assertEqual(int(completion["Denominator value"]), 7)
        exported = pd.read_csv(pd.io.common.StringIO(summary.to_csv(index=False)))
        self.assertEqual(exported[exported["Indicator"].eq("Assessment review completion rate")]["Value"].iloc[0], "42.9%")
        self.assertEqual(int(self.analysis.rule_frame["assessments"].sum()), 3)
        review_export = self.analysis.view[["assessment_id", "latest_action", "review_record_count"]]
        self.assertEqual(int(review_export["review_record_count"].sum()), 4)
        self.assertEqual(len(self.analysis.view), self.analysis.total_assessments)

    def test_operational_insights_follow_the_stored_counts(self):
        messages = " ".join(operational_insights(self.analysis))
        self.assertIn("3 latest assessments are awaiting professional review", messages)
        self.assertIn("1 older pending assessment remains in assessment history", messages)
        self.assertIn("Heart rate (1 assessment)", messages)
        self.assertIn("1 reviewed assessment in this view has an override", messages)


class AnalyticsAppTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        root = Path(self.workspace.name)
        shutil.copyfile(ROOT / "app.py", root / "app.py")
        data = root / "data"
        data.mkdir()
        registration_rows, assessment_rows, review_rows = known_tables()
        save_table(registration_rows, data / "patients.csv", REGISTRATION_COLUMNS)
        save_table(assessment_rows, data / "assessments.csv", ASSESSMENT_COLUMNS)
        save_table(review_rows, data / "professional_reviews.csv", REVIEW_COLUMNS)
        save_table(pd.DataFrame(columns=PROFESSIONAL_COLUMNS), data / "professionals.csv", PROFESSIONAL_COLUMNS)
        self.app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()

    def metrics(self):
        return {item.label: str(item.value) for item in self.app.metric}

    def widget(self, collection, label):
        return next(item for item in collection if item.label == label)

    def test_dashboard_and_analytics_render_the_known_counts(self):
        self.assertFalse(self.app.exception)
        dashboard = self.metrics()
        self.assertEqual(dashboard["Registered patients"], "7")
        self.assertEqual(dashboard["Total assessments"], "7")
        self.assertEqual(dashboard["Reviewed assessments"], "3")
        self.assertEqual(dashboard["All assessments awaiting review"], "4")
        self.assertEqual(dashboard["Latest assessments awaiting review"], "3")
        self.assertEqual(dashboard["Older pending assessments"], "1")
        self.widget(self.app.radio, "Navigation").set_value("Analytics & Decision Support").run()
        self.assertFalse(self.app.exception)
        analytics = self.metrics()
        self.assertEqual(analytics["Registered patients"], "7")
        self.assertEqual(analytics["Total saved assessments"], "7")
        self.assertEqual(analytics["Assessment review completion rate"], "42.9%")
        self.assertEqual(analytics["Latest pending assessments"], "3")
        self.assertEqual(analytics["Accepted recommendations"], "2 (66.7%)")
        self.assertEqual(analytics["Overridden recommendations"], "1 (33.3%)")
        visible = " ".join(item.value for item in list(self.app.caption) + list(self.app.markdown))
        self.assertIn("must not be added together", visible)
        self.assertIn("Review Queue contains 3", visible)
        self.widget(self.app.selectbox, "System-generated outcome").select(RED).run()
        filtered = self.metrics()
        self.assertEqual(filtered["Registered patients"], "7")
        self.assertEqual(filtered["Total saved assessments"], "3")
        self.assertEqual(filtered["Red-criterion assessments"], "3 (100.0%)")
        self.assertTrue(any(item.label == "Indicator summary" for item in self.app.download_button))


class EmptyAnalyticsAppTests(unittest.TestCase):
    def test_empty_dataset_renders_without_an_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copyfile(ROOT / "app.py", root / "app.py")
            data = root / "data"
            data.mkdir()
            for name, columns in (
                ("patients.csv", REGISTRATION_COLUMNS),
                ("assessments.csv", ASSESSMENT_COLUMNS),
                ("professional_reviews.csv", REVIEW_COLUMNS),
                ("professionals.csv", PROFESSIONAL_COLUMNS),
            ):
                save_table(pd.DataFrame(columns=columns), data / name, columns)
            app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()
            self.assertFalse(app.exception)
            navigation = next(item for item in app.radio if item.label == "Navigation")
            navigation.set_value("Analytics & Decision Support").run()
            self.assertFalse(app.exception)
            metrics = {item.label: str(item.value) for item in app.metric}
            self.assertEqual(metrics["Registered patients"], "0")
            self.assertEqual(metrics["Assessment review completion rate"], NOT_AVAILABLE)
            self.assertEqual(metrics["Average assessments per assessed patient"], NOT_AVAILABLE)
            visible = " ".join(item.value for item in list(app.markdown) + list(app.info) + list(app.caption))
            self.assertIn("No simulated registrations or assessments are stored.", visible)
