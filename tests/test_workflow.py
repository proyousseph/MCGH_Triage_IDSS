import shutil
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from inference_engine import Assessment, RED_SIGNS, evaluate
from patient_assessment import decision_comparison
from knowledge_base import (
    KNOWLEDGE_BASE,
    KNOWLEDGE_BASE_VERSION,
    RULES_BY_ID,
    HeartRateOutside,
    SignPresent,
)
from storage import (
    ASSESSMENT_COLUMNS,
    REGISTRATION_COLUMNS,
    REVIEW_COLUMNS,
    StorageError,
    load_table,
    project_assessment_review_status,
    project_registration_summary,
    save_table,
    validate_review_target,
)


ROOT = Path(__file__).resolve().parents[1]
RECORDS = (
    "patient_id,age,presenting_concern,arrival_time,review_status,suggested_priority\n"
    "MCGH-001,25,Simulated headache,2026-11-28 12:18:04,Awaiting review,Not assessed\n"
    "MCGH-002,40,Simulated abdominal discomfort,2026-11-28 12:18:22,Awaiting review,Not assessed\n"
)


class KnowledgeBaseTests(unittest.TestCase):
    def test_rules_are_versioned_and_source_linked(self):
        self.assertEqual({rule.rule_id for rule in KNOWLEDGE_BASE}, {"R01", "R02", "R03", "R04"})
        self.assertTrue(all(rule.active for rule in KNOWLEDGE_BASE))
        self.assertTrue(all(rule.source_url.startswith("https://") for rule in KNOWLEDGE_BASE))
        self.assertTrue(all(rule.version == KNOWLEDGE_BASE_VERSION for rule in KNOWLEDGE_BASE))
        self.assertEqual([rule.rule_id for rule in KNOWLEDGE_BASE], ["R01", "R02", "R03", "R04"])

    def test_executable_rules_match_displayed_metadata(self):
        self.assertEqual(len(RULES_BY_ID), len(KNOWLEDGE_BASE))
        engine_source = (ROOT / "inference_engine.py").read_text(encoding="utf-8")
        self.assertNotIn("HeartRateOutside(", engine_source)
        self.assertNotIn("<50", engine_source)
        self.assertNotIn(">150", engine_source)
        for rule in KNOWLEDGE_BASE:
            self.assertTrue(rule.name and rule.description and rule.condition and rule.explanation)
            self.assertEqual(rule.priority_outcome, "High acuity resuscitation area (simulation)")
            self.assertEqual(rule.source_reference.startswith("Interagency"), True)
            self.assertEqual(RULES_BY_ID[rule.rule_id], rule)
        for rule_id, label in RED_SIGNS.items():
            predicate = RULES_BY_ID[rule_id].predicate
            self.assertIsInstance(predicate, SignPresent)
            self.assertEqual(predicate.label, label)
            self.assertIn(label, RULES_BY_ID[rule_id].condition)
        heart_rule = RULES_BY_ID["R04"]
        self.assertIsInstance(heart_rule.predicate, HeartRateOutside)
        self.assertEqual((heart_rule.predicate.below, heart_rule.predicate.above), (50, 150))
        self.assertIn("50", heart_rule.condition)
        self.assertIn("150", heart_rule.condition)
        boundary = evaluate(Assessment(19, dict.fromkeys(RED_SIGNS, False), 50, False))
        outside = evaluate(Assessment(19, dict.fromkeys(RED_SIGNS, False), 49, False))
        self.assertEqual(boundary.rule_ids, ())
        self.assertEqual(outside.rule_ids, ("R04",))
        self.assertEqual(outside.suggested_priority, heart_rule.priority_outcome)

    def test_no_supported_rule_is_explicit(self):
        result = evaluate(Assessment(19, dict.fromkeys(RED_SIGNS, False), 80, False))
        self.assertEqual(result.outcome, "Professional review required")
        self.assertEqual(result.suggested_priority, "Professional review required")
        self.assertEqual(result.rule_ids, ())
        self.assertTrue(result.professional_review_required)

    def test_multiple_rules_keep_all_matches_and_explanation(self):
        result = evaluate(Assessment(19, dict.fromkeys(RED_SIGNS, True), 49, False))
        self.assertEqual(result.rule_ids, ("R01", "R02", "R03", "R04"))
        self.assertEqual(len(result.explanation), 4)
        self.assertEqual(result.suggested_priority, "High acuity resuscitation area (simulation)")


class DecisionComparisonTests(unittest.TestCase):
    def test_latest_pending_assessment_is_not_given_an_older_decision(self):
        current = {
            "assessment_id": "MCGH-A-002",
            "patient_id": "MCGH-001",
            "assessment_time": "2026-11-29 10:00:00",
            "outcome": "Professional review required",
            "suggested_priority": "Professional review required",
        }
        history = pd.DataFrame([
            {
                "assessment_id": "MCGH-A-001",
                "patient_id": "MCGH-001",
                "assessment_time": "2026-11-29 09:00:00",
                "outcome": "Red criterion matched (simulation)",
                "suggested_priority": "High acuity resuscitation area (simulation)",
            },
            current,
        ])
        reviews = pd.DataFrame([{
            "assessment_id": "MCGH-A-001",
            "patient_id": "MCGH-001",
            "review_time": "2026-11-29 09:30:00",
            "reviewer_id": "MCGH-P-001",
            "review_action": "Accept system suggestion",
            "final_priority": "High acuity resuscitation area (simulation)",
            "review_comment": "Accepted the simulated suggestion.",
        }])
        view = decision_comparison(current, reviews, history)
        self.assertTrue(view["latest_assessment_pending"])
        self.assertEqual(view["latest_assessment_id"], "MCGH-A-002")
        self.assertIsNone(view["latest_review"])
        self.assertEqual(view["system_outcome"], "Professional review required")
        self.assertEqual(list(view["previous_assessment_reviews"]["assessment_id"]), ["MCGH-A-001"])

    def test_override_history_preserves_system_recommendation(self):
        assessment = {
            "assessment_id": "MCGH-A-001",
            "patient_id": "MCGH-001",
            "assessment_time": "2026-11-29 09:00:00",
            "outcome": "Red criterion matched (simulation)",
            "suggested_priority": "High acuity resuscitation area (simulation)",
        }
        reviews = pd.DataFrame([
            {
                "assessment_id": "MCGH-A-001",
                "review_action": "Accept system suggestion",
                "final_priority": "High acuity resuscitation area (simulation)",
                "review_comment": "Accepted for the simulation.",
                "reviewer_id": "MCGH-P-001",
                "review_time": "2026-11-29 09:10:00",
            },
            {
                "assessment_id": "MCGH-A-001",
                "review_action": "Override suggestion",
                "final_priority": "Professional review required",
                "review_comment": "Override recorded for the simulation.",
                "reviewer_id": "MCGH-P-002",
                "review_time": "2026-11-29 09:20:00",
            },
        ])
        view = decision_comparison(assessment, reviews, pd.DataFrame([assessment]))
        self.assertEqual(view["system_priority"], "High acuity resuscitation area (simulation)")
        self.assertEqual(view["latest_review"]["review_action"], "Override suggestion")
        self.assertEqual(view["latest_review"]["review_comment"], "Override recorded for the simulation.")
        self.assertEqual(view["earlier_reviews"].iloc[0]["review_action"], "Accept system suggestion")
        self.assertFalse(view["latest_assessment_pending"])


class StorageTests(unittest.TestCase):
    def test_separate_tables_persist_without_touching_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            assessment_path = root / "assessments.csv"
            review_path = root / "professional_reviews.csv"
            backup = root / "patients_backup.csv"
            backup.write_text(RECORDS, encoding="utf-8")
            before = backup.read_bytes()
            save_table(pd.DataFrame([{"assessment_id": "MCGH-A-001", "patient_id": "MCGH-001"}]), assessment_path, ASSESSMENT_COLUMNS)
            save_table(pd.DataFrame([{"review_id": "MCGH-R-001", "assessment_id": "MCGH-A-001"}]), review_path, REVIEW_COLUMNS)
            self.assertEqual(load_table(assessment_path, ASSESSMENT_COLUMNS).iloc[0]["assessment_id"], "MCGH-A-001")
            self.assertEqual(load_table(review_path, REVIEW_COLUMNS).iloc[0]["review_id"], "MCGH-R-001")
            self.assertEqual(before, backup.read_bytes())

    def test_unreadable_csv_is_not_replaced(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "patients.csv"
            path.write_bytes(b"\xff\xfe")
            before = path.read_bytes()
            with self.assertRaises(StorageError):
                save_table(pd.DataFrame([{"patient_id": "MCGH-009"}]), path, REGISTRATION_COLUMNS)
            self.assertEqual(path.read_bytes(), before)
            with self.assertRaises(StorageError):
                load_table(path, REGISTRATION_COLUMNS)
            missing = Path(temp) / "new.csv"
            save_table(pd.DataFrame([{"patient_id": "MCGH-001"}]), missing, REGISTRATION_COLUMNS)
            self.assertEqual(load_table(missing, REGISTRATION_COLUMNS).iloc[0]["patient_id"], "MCGH-001")

    def test_latest_unreviewed_assessment_clears_stale_reviewed_status(self):
        patients = pd.DataFrame([{
            "patient_id": "MCGH-001",
            "age": 25,
            "presenting_concern": "Simulated headache",
            "arrival_time": "2026-11-28 12:18:04",
            "review_status": "Reviewed",
            "suggested_priority": "Professional review required",
        }])
        assessments = pd.DataFrame([
            {
                "assessment_id": "MCGH-A-001",
                "patient_id": "MCGH-001",
                "assessment_time": "2026-11-28 12:20:00",
                "outcome": "Red criterion matched (simulation)",
                "suggested_priority": "High acuity resuscitation area (simulation)",
                "record_status": "Reviewed",
            },
            {
                "assessment_id": "MCGH-A-002",
                "patient_id": "MCGH-001",
                "assessment_time": "2026-11-28 13:00:00",
                "outcome": "Professional review required",
                "suggested_priority": "Professional review required",
                "record_status": "Awaiting professional review",
            },
        ])
        reviews = pd.DataFrame([{
            "review_id": "MCGH-R-001",
            "assessment_id": "MCGH-A-001",
            "patient_id": "MCGH-001",
            "final_priority": "No supported recommendation",
            "original_priority": "High acuity resuscitation area (simulation)",
        }])
        summary = project_registration_summary(patients, assessments, reviews)
        self.assertEqual(summary.iloc[0]["review_status"], "Awaiting review")
        self.assertEqual(summary.iloc[0]["suggested_priority"], "Professional review required")
        self.assertEqual(summary.iloc[0]["age"], 25)
        self.assertEqual(assessments.iloc[0]["outcome"], "Red criterion matched (simulation)")
        marked = project_assessment_review_status(assessments, reviews)
        self.assertEqual(marked.iloc[0]["record_status"], "Reviewed")
        self.assertEqual(marked.iloc[1]["record_status"], "Awaiting professional review")
        self.assertEqual(marked.iloc[0]["outcome"], "Red criterion matched (simulation)")

    def test_reviewed_summary_keeps_system_suggestion(self):
        patients = pd.DataFrame([{
            "patient_id": "MCGH-103",
            "age": 45,
            "presenting_concern": "Simulated heavy bleeding",
            "arrival_time": "2026-11-29 09:10:00",
            "review_status": "Reviewed",
            "suggested_priority": "Professional review required",
        }])
        assessments = pd.DataFrame([{
            "assessment_id": "MCGH-A-103",
            "patient_id": "MCGH-103",
            "assessment_time": "2026-11-29 09:12:00",
            "outcome": "Red criterion matched (simulation)",
            "suggested_priority": "High acuity resuscitation area (simulation)",
            "record_status": "Reviewed",
        }])
        reviews = pd.DataFrame([{
            "assessment_id": "MCGH-A-103",
            "patient_id": "MCGH-103",
            "final_priority": "Professional review required",
            "original_priority": "High acuity resuscitation area (simulation)",
        }])
        summary = project_registration_summary(patients, assessments, reviews)
        self.assertEqual(summary.iloc[0]["review_status"], "Reviewed")
        self.assertEqual(summary.iloc[0]["suggested_priority"], "High acuity resuscitation area (simulation)")
        self.assertEqual(assessments.iloc[0]["suggested_priority"], "High acuity resuscitation area (simulation)")

    def test_review_requires_matching_assessment(self):
        patients = pd.DataFrame([{"patient_id": "MCGH-001"}])
        assessments = pd.DataFrame([{"assessment_id": "MCGH-A-001", "patient_id": "MCGH-001"}])
        validate_review_target({"assessment_id": "MCGH-A-001", "patient_id": "MCGH-001"}, patients, assessments)
        with self.assertRaises(StorageError):
            validate_review_target({"assessment_id": "MCGH-A-999", "patient_id": "MCGH-001"}, patients, assessments)
        with self.assertRaises(StorageError):
            validate_review_target({"assessment_id": "MCGH-A-001", "patient_id": "MCGH-002"}, patients, assessments)


class ReviewWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        root = Path(self.workspace.name)
        shutil.copyfile(ROOT / "app.py", root / "app.py")
        (root / "data").mkdir()
        (root / "data" / "patients.csv").write_text(RECORDS, encoding="utf-8")
        self.assessments = root / "data" / "assessments.csv"
        self.reviews = root / "data" / "professional_reviews.csv"
        self.app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()

    def select_patient_and_save_assessment(self):
        self.app.radio[0].set_value("Patient Assessment").run()
        self.app.selectbox[0].select("MCGH-001").run()
        for choice in self.app.selectbox[1:]:
            choice.select("No")
        self.app.number_input[0].set_value(80)
        self.app.button[0].click().run()
        self.assertFalse(self.app.exception)

    def test_assessment_persists_and_can_be_reopened(self):
        self.select_patient_and_save_assessment()
        self.assertTrue(self.assessments.exists())
        saved = pd.read_csv(self.assessments)
        self.assertEqual(saved.iloc[0]["patient_id"], "MCGH-001")
        self.app.run()
        self.app.get_by_key("history_MCGH-001").set_value("MCGH-A-001").run()
        self.assertFalse(self.app.exception)
        self.assertTrue(any("Saved assessment" in item.value for item in self.app.markdown))

    def test_review_acceptance_and_override_are_append_only(self):
        assessment = pd.DataFrame([{
            "assessment_id": "MCGH-A-001",
            "patient_id": "MCGH-001",
            "suggested_priority": "Professional review required",
            "outcome": "Professional review required",
        }])
        review_rows = pd.DataFrame([
            {
                "review_id": "MCGH-R-001",
                "assessment_id": "MCGH-A-001",
                "patient_id": "MCGH-001",
                "review_time": "2026-11-28 15:00:00",
                "reviewer_id": "reviewer-001",
                "review_action": "Accept system suggestion",
                "original_outcome": "Professional review required",
                "original_priority": "Professional review required",
                "final_priority": "Professional review required",
                "review_comment": "Accepted for simulated demonstration.",
            },
            {
                "review_id": "MCGH-R-002",
                "assessment_id": "MCGH-A-001",
                "patient_id": "MCGH-001",
                "review_time": "2026-11-28 15:01:00",
                "reviewer_id": "reviewer-002",
                "review_action": "Override suggestion",
                "original_outcome": "Professional review required",
                "original_priority": "Professional review required",
                "final_priority": "No supported recommendation",
                "review_comment": "Override recorded for the simulated case.",
            },
        ])
        save_table(review_rows, self.reviews, REVIEW_COLUMNS)
        saved = load_table(self.reviews, REVIEW_COLUMNS)
        self.assertEqual(len(assessment), 1)
        self.assertEqual(len(review_rows), 2)
        self.assertEqual(review_rows.iloc[1]["original_priority"], assessment.iloc[0]["suggested_priority"])
        self.assertEqual(review_rows.iloc[1]["final_priority"], "No supported recommendation")
        self.assertEqual(len(saved), 2)
        self.assertEqual(saved.iloc[0]["review_action"], "Accept system suggestion")
        self.assertEqual(saved.iloc[1]["review_action"], "Override suggestion")

    def test_pending_latest_assessment_is_labelled_in_the_interface(self):
        from storage import ASSESSMENT_COLUMNS, REVIEW_COLUMNS, save_table

        save_table(pd.DataFrame([
            {
                "assessment_id": "MCGH-A-001",
                "patient_id": "MCGH-001",
                "assessment_time": "2026-11-29 09:00:00",
                "outcome": "Red criterion matched (simulation)",
                "suggested_priority": "High acuity resuscitation area (simulation)",
                "record_status": "Reviewed",
                "rule_ids": "[]",
                "explanation": "[\"Unresponsive was marked present.\"]",
                "missing_information": "[]",
            },
            {
                "assessment_id": "MCGH-A-002",
                "patient_id": "MCGH-001",
                "assessment_time": "2026-11-29 10:00:00",
                "outcome": "Professional review required",
                "suggested_priority": "Professional review required",
                "record_status": "Awaiting professional review",
                "rule_ids": "[]",
                "explanation": "[]",
                "missing_information": "[\"Heart rate\"]",
            },
        ]), self.assessments, ASSESSMENT_COLUMNS)
        save_table(pd.DataFrame([{
            "review_id": "MCGH-R-001",
            "assessment_id": "MCGH-A-001",
            "patient_id": "MCGH-001",
            "review_time": "2026-11-29 09:30:00",
            "reviewer_id": "MCGH-P-001",
            "review_action": "Accept system suggestion",
            "original_outcome": "Red criterion matched (simulation)",
            "original_priority": "High acuity resuscitation area (simulation)",
            "final_priority": "High acuity resuscitation area (simulation)",
            "review_comment": "Accepted the earlier simulated suggestion.",
        }]), self.reviews, REVIEW_COLUMNS)
        self.app.run()
        self.app.radio[0].set_value("Patient Assessment").run()
        self.app.selectbox[0].select("MCGH-001").run()
        visible = " ".join(item.value for item in list(self.app.markdown) + list(self.app.info) + list(self.app.warning))
        self.assertIn("The latest assessment MCGH-A-002 is awaiting professional review", visible)
        self.assertIn("Awaiting professional review", visible)
        self.assertIn("Original system recommendation", visible)
        self.assertIn("Previous professional decisions belong to other assessments", visible)
        self.assertIn("Missing information: Heart rate", visible)


if __name__ == "__main__":
    unittest.main()
