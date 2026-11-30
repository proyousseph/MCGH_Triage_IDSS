import hashlib
import shutil
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from review_queue import (
    ALL_MISSING,
    ALL_OUTCOMES,
    DEFAULT_SORT,
    MISSING_NONE,
    MISSING_UNKNOWN,
    MISSING_RECORDED,
    PENDING_STATUS,
    SORT_LONGEST_WAIT,
    SORT_NEWEST,
    SORT_OLDEST,
    SORT_SHORTEST_WAIT,
    apply_queue_filters,
    build_review_queue,
    format_elapsed,
    missing_information_status,
    older_pending_assessments,
    queue_summary,
)
from storage import ASSESSMENT_COLUMNS, PROFESSIONAL_COLUMNS, REVIEW_COLUMNS, save_table


ROOT = Path(__file__).resolve().parents[1]
LIVE_DATA = ROOT / "data"
NOW = datetime(2026, 11, 29, 12, 0, 0)
LIVE_HASHES: dict[str, str] = {}


def setUpModule():
    for path in LIVE_DATA.glob("*.csv"):
        LIVE_HASHES[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()


def tearDownModule():
    for path in LIVE_DATA.glob("*.csv"):
        current = hashlib.sha256(path.read_bytes()).hexdigest()
        if current != LIVE_HASHES.get(path.name):
            raise AssertionError(f"{path.name} changed during the review-queue tests")


def row(**values) -> dict[str, object]:
    record = {column: "" for column in ASSESSMENT_COLUMNS}
    record.update(values)
    return record


def assessments(*records: dict[str, object]) -> pd.DataFrame:
    return pd.DataFrame(records)


def review(assessment_id: str, patient_id: str, action: str = "Accept system suggestion", **values) -> dict[str, object]:
    record = {column: "" for column in REVIEW_COLUMNS}
    record.update({
        "review_id": values.pop("review_id", "MCGH-R-001"),
        "assessment_id": assessment_id,
        "patient_id": patient_id,
        "review_action": action,
        "original_priority": "High acuity resuscitation area (simulation)",
        "final_priority": "High acuity resuscitation area (simulation)",
    })
    record.update(values)
    return record


class QueueEligibilityTests(unittest.TestCase):
    def test_new_unreviewed_assessment_appears_once(self):
        empty = build_review_queue(pd.DataFrame(columns=ASSESSMENT_COLUMNS), pd.DataFrame(), NOW)
        self.assertTrue(empty.empty)
        queued = build_review_queue(assessments(row(
            assessment_id="MCGH-A-001",
            patient_id="MCGH-001",
            assessment_time="2026-11-29 09:00:00",
            outcome="Professional review required",
            suggested_priority="Professional review required",
            rule_ids="[]",
            missing_information="[]",
        )), pd.DataFrame(), NOW)
        self.assertEqual(queued["assessment_id"].tolist(), ["MCGH-A-001"])
        self.assertEqual(queued.iloc[0]["review_status"], PENDING_STATUS)
        self.assertEqual(len(queued.drop_duplicates("assessment_id")), 1)

    def test_reviewed_latest_assessment_is_excluded(self):
        queued = build_review_queue(
            assessments(row(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-29 09:00:00")),
            pd.DataFrame([review("MCGH-A-001", "MCGH-001")]),
            NOW,
        )
        self.assertTrue(queued.empty)

    def test_older_review_does_not_clear_a_newer_assessment(self):
        queued = build_review_queue(assessments(
            row(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-29 09:00:00", outcome="Red criterion matched (simulation)", suggested_priority="High acuity resuscitation area (simulation)"),
            row(assessment_id="MCGH-A-002", patient_id="MCGH-001", assessment_time="2026-11-29 10:00:00", outcome="Professional review required", suggested_priority="Professional review required", missing_information='["Heart rate"]'),
        ), pd.DataFrame([review("MCGH-A-001", "MCGH-001")]), NOW)
        self.assertEqual(queued["assessment_id"].tolist(), ["MCGH-A-002"])
        self.assertEqual(queued.iloc[0]["missing_information_status"], MISSING_RECORDED)
        still_pending = older_pending_assessments(assessments(
            row(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-29 09:00:00"),
            row(assessment_id="MCGH-A-002", patient_id="MCGH-001", assessment_time="2026-11-29 10:00:00"),
        ), pd.DataFrame())
        self.assertEqual(still_pending["assessment_id"].tolist(), ["MCGH-A-001"])

    def test_older_pending_assessment_stays_out_of_the_queue_and_in_history(self):
        source = assessments(
            row(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-29 09:00:00", outcome="Insufficient information"),
            row(assessment_id="MCGH-A-002", patient_id="MCGH-001", assessment_time="2026-11-29 11:00:00", outcome="Professional review required"),
        )
        original = source.copy()
        queued = build_review_queue(source, pd.DataFrame(), NOW)
        older = older_pending_assessments(source, pd.DataFrame([review("MCGH-A-002", "MCGH-001")]))
        pd.testing.assert_frame_equal(source, original)
        self.assertEqual(queued["assessment_id"].tolist(), ["MCGH-A-002"])
        self.assertEqual(older["assessment_id"].tolist(), ["MCGH-A-001"])

    def test_multiple_reviews_and_mismatched_ids(self):
        source = assessments(row(
            assessment_id="MCGH-A-001",
            patient_id="MCGH-001",
            assessment_time="2026-11-29 09:00:00",
            suggested_priority="High acuity resuscitation area (simulation)",
        ))
        mismatched = build_review_queue(source, pd.DataFrame([
            review("MCGH-A-001", "MCGH-999", review_id="MCGH-R-001"),
            review("MCGH-A-777", "MCGH-001", review_id="MCGH-R-002"),
        ]), NOW)
        self.assertEqual(mismatched["assessment_id"].tolist(), ["MCGH-A-001"])
        reviewed = build_review_queue(source, pd.DataFrame([
            review("MCGH-A-001", "MCGH-001", "Accept system suggestion", review_id="MCGH-R-001"),
            review("MCGH-A-001", "MCGH-001", "Override suggestion", review_id="MCGH-R-002", final_priority="Professional review required"),
        ]), NOW)
        self.assertTrue(reviewed.empty)
        self.assertEqual(source.iloc[0]["suggested_priority"], "High acuity resuscitation area (simulation)")

    def test_duplicate_latest_rows_produce_one_queue_entry(self):
        queued = build_review_queue(assessments(
            row(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-29 09:00:00"),
            row(assessment_id=" MCGH-A-002 ", patient_id=" MCGH-001 ", assessment_time="2026-11-29 10:00:00"),
            row(assessment_id="MCGH-A-005", patient_id="MCGH-002", assessment_time="2026-11-29 09:30:00"),
            row(assessment_id="MCGH-A-005", patient_id="MCGH-003", assessment_time="2026-11-29 09:40:00"),
        ), pd.DataFrame(), NOW)
        self.assertEqual(queued["assessment_id"].tolist(), ["MCGH-A-002"])
        self.assertEqual(queued["patient_id"].nunique(), len(queued))

    def test_dashboard_style_count_includes_older_rows_the_queue_omits(self):
        source = assessments(
            row(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-29 09:00:00"),
            row(assessment_id="MCGH-A-002", patient_id="MCGH-001", assessment_time="2026-11-29 10:00:00"),
        )
        reviews = pd.DataFrame(columns=REVIEW_COLUMNS)
        dashboard_awaiting = int((~source["assessment_id"].isin(set(reviews["assessment_id"] if not reviews.empty else []))).sum())
        self.assertEqual(dashboard_awaiting, 2)
        self.assertEqual(len(build_review_queue(source, reviews, NOW)), 1)


class QueuePresentationTests(unittest.TestCase):
    def setUp(self):
        self.queue = build_review_queue(assessments(
            row(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-29 09:00:00", outcome="Red criterion matched (simulation)", suggested_priority="High acuity resuscitation area (simulation)", rule_ids='["R01"]', missing_information="[]"),
            row(assessment_id="MCGH-A-002", patient_id="MCGH-002", assessment_time="2026-11-29 10:00:00", outcome="Professional review required", suggested_priority="Professional review required", rule_ids="[]", missing_information='["Heart rate"]'),
            row(assessment_id="MCGH-A-003", patient_id="MCGH-003", assessment_time="2026-11-28 08:00:00", outcome="Insufficient information", suggested_priority="No supported recommendation", rule_ids="[]", missing_information='["Age"]'),
        ), pd.DataFrame(), NOW)

    def test_default_order_is_oldest_assessment_first(self):
        self.assertEqual(DEFAULT_SORT, SORT_OLDEST)
        self.assertEqual(self.queue["assessment_id"].tolist(), ["MCGH-A-003", "MCGH-A-001", "MCGH-A-002"])

    def test_timestamp_and_elapsed_sorting(self):
        newest = apply_queue_filters(self.queue, order=SORT_NEWEST)
        self.assertEqual(newest["assessment_id"].tolist(), ["MCGH-A-002", "MCGH-A-001", "MCGH-A-003"])
        longest = apply_queue_filters(self.queue, order=SORT_LONGEST_WAIT)
        self.assertEqual(longest["assessment_id"].tolist(), ["MCGH-A-003", "MCGH-A-001", "MCGH-A-002"])
        shortest = apply_queue_filters(self.queue, order=SORT_SHORTEST_WAIT)
        self.assertEqual(shortest["assessment_id"].tolist(), ["MCGH-A-002", "MCGH-A-001", "MCGH-A-003"])

    def test_elapsed_time_calculation(self):
        self.assertEqual(format_elapsed("2026-11-29 09:30:00", NOW), ("2 h 30 min", 9000))
        self.assertEqual(format_elapsed("2026-11-28 10:00:00", NOW)[0], "1 d 2 h")
        self.assertEqual(format_elapsed("2026-11-29 11:59:30", NOW)[0], "under 1 min")
        self.assertEqual(format_elapsed("2026-11-29 13:00:00", NOW)[0], "Assessment time is ahead of the clock")
        self.assertEqual(format_elapsed("not a time", NOW)[0], "Unavailable")
        self.assertEqual(self.queue.loc[self.queue["assessment_id"].eq("MCGH-A-001"), "elapsed_time"].iloc[0], "3 h 0 min")

    def test_search_filters_and_summary_use_the_shown_rows(self):
        by_patient = apply_queue_filters(self.queue, patient_query="mcgh-002")
        by_assessment = apply_queue_filters(self.queue, assessment_query="A-003")
        by_outcome = apply_queue_filters(self.queue, outcome="Red criterion matched (simulation)")
        by_missing = apply_queue_filters(self.queue, missing_status=MISSING_RECORDED)
        by_date = apply_queue_filters(self.queue, date_from=date(2026, 11, 29), date_to=date(2026, 11, 29))
        inverted = apply_queue_filters(self.queue, date_from=date(2026, 11, 30), date_to=date(2026, 11, 29))
        self.assertEqual(by_patient["assessment_id"].tolist(), ["MCGH-A-002"])
        self.assertEqual(by_assessment["assessment_id"].tolist(), ["MCGH-A-003"])
        self.assertEqual(by_outcome["matched_rules"].iloc[0], "R01")
        self.assertEqual(sorted(by_missing["assessment_id"].tolist()), ["MCGH-A-002", "MCGH-A-003"])
        self.assertEqual(by_date["assessment_id"].tolist(), ["MCGH-A-001", "MCGH-A-002"])
        self.assertTrue(inverted.empty)
        summary = queue_summary(by_date)
        self.assertEqual(summary, {"total": 2, "red": 1, "referral": 1, "insufficient": 0, "denominator": 2})
        self.assertEqual(summary["red"] + summary["referral"] + summary["insufficient"], summary["denominator"])
        self.assertEqual(queue_summary(self.queue.iloc[0:0])["total"], 0)

    def test_missing_information_labels(self):
        self.assertEqual(missing_information_status("[]"), MISSING_NONE)
        self.assertEqual(missing_information_status('["Heart rate"]'), MISSING_RECORDED)
        self.assertEqual(missing_information_status(""), MISSING_UNKNOWN)
        self.assertEqual(missing_information_status("not-json"), MISSING_UNKNOWN)
        self.assertIn(ALL_OUTCOMES, (ALL_OUTCOMES, ALL_MISSING))


class QueueAppTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        root = Path(self.workspace.name)
        shutil.copyfile(ROOT / "app.py", root / "app.py")
        data = root / "data"
        data.mkdir()
        pd.DataFrame([
            {"patient_id": "MCGH-001", "age": 25, "presenting_concern": "Simulated queue case", "arrival_time": "2026-11-29 08:00:00", "review_status": "Awaiting review", "suggested_priority": "Not assessed"},
            {"patient_id": "MCGH-002", "age": 40, "presenting_concern": "Simulated second case", "arrival_time": "2026-11-29 08:05:00", "review_status": "Awaiting review", "suggested_priority": "Not assessed"},
        ]).to_csv(data / "patients.csv", index=False)
        save_table(pd.DataFrame([
            row(assessment_id="MCGH-A-001", patient_id="MCGH-001", assessment_time="2026-11-29 09:00:00", age=25, outcome="Professional review required", suggested_priority="Professional review required", rule_ids="[]", explanation="[]", missing_information='["Heart rate"]', knowledge_base_version="mcgh-iitt12-subset-1.0", source_section="Step 3 (clinical concern), plus prototype safeguard", record_status=PENDING_STATUS),
            row(assessment_id="MCGH-A-009", patient_id="MCGH-001", assessment_time="2026-11-29 08:00:00", age=25, outcome="Red criterion matched (simulation)", suggested_priority="High acuity resuscitation area (simulation)", rule_ids='["R01"]', explanation='["Unresponsive was marked present."]', missing_information="[]", record_status="Reviewed"),
            row(assessment_id="MCGH-A-002", patient_id="MCGH-002", assessment_time="2026-11-29 10:00:00", age=40, outcome="Insufficient information", suggested_priority="No supported recommendation", rule_ids="[]", explanation="[]", missing_information="[]", record_status=PENDING_STATUS),
        ]), data / "assessments.csv", ASSESSMENT_COLUMNS)
        save_table(pd.DataFrame([review("MCGH-A-009", "MCGH-001", review_id="MCGH-R-009", original_priority="High acuity resuscitation area (simulation)")]), data / "professional_reviews.csv", REVIEW_COLUMNS)
        save_table(pd.DataFrame([{
            "professional_id": "MCGH-P-001",
            "full_name": "Amina Hassan",
            "role": "Doctor",
            "department": "Emergency Department",
            "registration_time": "2026-11-29 08:30:00",
            "status": "Active",
        }]), data / "professionals.csv", PROFESSIONAL_COLUMNS)
        self.assessments = data / "assessments.csv"
        self.reviews = data / "professional_reviews.csv"
        self.app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()

    def open_queue(self):
        self.widget(self.app.radio, "Navigation").set_value("Professional Review Queue").run()
        self.assertFalse(self.app.exception)

    def widget(self, collection, label):
        return next(item for item in collection if item.label == label)

    def test_empty_queue_message(self):
        self.assessments.write_text(",".join(ASSESSMENT_COLUMNS) + "\n", encoding="utf-8")
        self.reviews.write_text(",".join(REVIEW_COLUMNS) + "\n", encoding="utf-8")
        self.open_queue()
        self.assertEqual(str(self.app.metric[0].value), "0")
        self.assertTrue(any("No latest assessments are awaiting professional review." in item.value for item in self.app.info))

    def test_filters_navigation_acceptance_override_and_new_assessment(self):
        self.open_queue()
        self.assertEqual([str(metric.value) for metric in self.app.metric[:4]], ["2", "0", "1", "1"])
        self.assertTrue(any("oldest first" in item.value for item in self.app.caption))
        self.app.text_input[0].set_value("MCGH-002").run()
        self.assertEqual(str(self.app.metric[0].value), "1")
        self.app.text_input[0].set_value("").run()
        self.widget(self.app.selectbox, "System-generated outcome").select("Insufficient information").run()
        self.assertEqual(str(self.app.metric[0].value), "1")
        self.assertEqual(str(self.app.metric[3].value), "1")
        self.widget(self.app.selectbox, "System-generated outcome").select(ALL_OUTCOMES).run()
        self.widget(self.app.selectbox, "Missing information status").select(MISSING_RECORDED).run()
        self.assertEqual(str(self.app.metric[0].value), "1")
        self.widget(self.app.selectbox, "Missing information status").select(ALL_MISSING).run()
        self.widget(self.app.selectbox, "Queue order").select(SORT_NEWEST).run()
        self.assertTrue(any("newest first" in item.value for item in self.app.caption))

        self.widget(self.app.selectbox, "Assessment to review").select("MCGH-A-001").run()
        self.widget(self.app.button, "Open for professional review").click().run()
        self.assertEqual(self.widget(self.app.radio, "Navigation").value, "Patient Assessment")
        self.assertEqual(self.app.selectbox[0].value, "MCGH-001")
        self.assertEqual(self.app.get_by_key("history_MCGH-001").value, "MCGH-A-001")
        visible = " ".join(item.value for item in list(self.app.markdown) + list(self.app.info) + list(self.app.warning))
        self.assertIn("Original system recommendation", visible)
        self.assertIn("Professional review required", visible)
        self.assertIn("Missing information: Heart rate", visible)
        self.assertIn("mcgh-iitt12-subset-1.0", visible)

        self.app.text_area[0].set_value("Accepted from the review queue.")
        self.widget(self.app.button, "Save professional review").click().run()
        self.assertFalse(self.app.exception)
        saved_reviews = pd.read_csv(self.reviews)
        accepted = saved_reviews[saved_reviews["assessment_id"].astype(str).eq("MCGH-A-001")].iloc[-1]
        self.assertEqual(accepted["review_action"], "Accept system suggestion")
        self.assertEqual(accepted["original_priority"], "Professional review required")
        saved_assessments = pd.read_csv(self.assessments)
        self.assertEqual(saved_assessments.loc[saved_assessments["assessment_id"].eq("MCGH-A-001"), "suggested_priority"].iloc[0], "Professional review required")

        self.open_queue()
        options = " ".join(str(option) for option in self.widget(self.app.selectbox, "Assessment to review").options)
        self.assertNotIn("MCGH-A-001", options)
        self.assertIn("MCGH-A-002", options)
        self.widget(self.app.selectbox, "Assessment to review").select("MCGH-A-002").run()
        self.widget(self.app.button, "Open for professional review").click().run()
        self.widget(self.app.radio, "Review action").set_value("Override suggestion")
        self.widget(self.app.selectbox, "Override priority (used only when overriding)").select("Professional review required")
        self.app.text_area[0].set_value("Override recorded from the review queue.")
        self.widget(self.app.button, "Save professional review").click().run()
        overridden = pd.read_csv(self.reviews)
        override = overridden[overridden["assessment_id"].astype(str).eq("MCGH-A-002")].iloc[-1]
        self.assertEqual(override["review_action"], "Override suggestion")
        self.assertEqual(override["final_priority"], "Professional review required")
        self.assertEqual(override["original_priority"], "No supported recommendation")
        priority = pd.read_csv(self.assessments)
        self.assertEqual(priority.loc[priority["assessment_id"].eq("MCGH-A-002"), "suggested_priority"].iloc[0], "No supported recommendation")

        self.open_queue()
        self.assertTrue(any("No latest assessments are awaiting professional review." in item.value for item in self.app.info))
        self.widget(self.app.radio, "Navigation").set_value("Patient Assessment").run()
        self.app.selectbox[0].select("MCGH-001").run()
        self.app.get_by_key("history_MCGH-001").set_value("New assessment").run()
        self.widget(self.app.button, "Evaluate and save assessment").click().run()
        self.assertFalse(self.app.exception)
        self.open_queue()
        reopened = pd.read_csv(self.assessments)
        new_id = str(reopened.iloc[-1]["assessment_id"])
        shown = " ".join(str(option) for option in self.widget(self.app.selectbox, "Assessment to review").options)
        self.assertIn(new_id, shown)
        self.assertNotIn("MCGH-A-001", shown)
        history = pd.read_csv(self.reviews)
        self.assertEqual(history[history["assessment_id"].astype(str).eq("MCGH-A-001")]["review_action"].iloc[0], "Accept system suggestion")
        self.assertEqual(reopened.loc[reopened["assessment_id"].eq("MCGH-A-001"), "suggested_priority"].iloc[0], "Professional review required")
