import io
import shutil
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

from inference_engine import Assessment, RED_SIGNS, evaluate

ROOT = Path(__file__).resolve().parents[1]
RECORDS = (
    "patient_id,age,presenting_concern,arrival_time,review_status,suggested_priority\n"
    "MCGH-001,25,Simulated headache,2026-11-28 12:18:04,Awaiting review,Not assessed\n"
    "MCGH-002,40,Simulated abdominal discomfort,2026-11-28 12:18:22,Awaiting review,Not assessed\n"
    "MCGH-003,19,Simulated ankle injury,2026-11-28 12:18:39,Awaiting review,Not assessed\n"
)


class InferenceTests(unittest.TestCase):
    def test_scope_and_unknowns(self):
        self.assertEqual(evaluate(Assessment(None, {}, None, None)).outcome, "Insufficient information")
        self.assertEqual(evaluate(Assessment(11, {}, None, None)).outcome, "Professional review required")
        result = evaluate(Assessment(12, dict.fromkeys(RED_SIGNS), None, None))
        self.assertEqual(result.outcome, "Insufficient information")
        self.assertEqual(len(result.explanation), 5)

    def test_each_red_sign_and_combined_matches(self):
        for rule in RED_SIGNS:
            with self.subTest(rule=rule):
                signs = dict.fromkeys(RED_SIGNS)
                signs[rule] = True
                result = evaluate(Assessment(12, signs, None, None))
                self.assertEqual(result.rule_ids, (rule,))
                self.assertEqual(result.source_section, "Step 1")
                self.assertTrue(result.source_url.startswith("https://cdn.who.int/"))
        result = evaluate(Assessment(19, dict.fromkeys(RED_SIGNS, True), 49, True))
        self.assertEqual(result.rule_ids, (*RED_SIGNS, "R04"))
        partial = dict.fromkeys(RED_SIGNS)
        partial["R01"] = True
        partial_result = evaluate(Assessment(30, partial, None, None))
        self.assertEqual(partial_result.outcome, "Red criterion matched (simulation)")
        self.assertEqual(partial_result.rule_ids, ("R01",))
        self.assertIn("Heart rate", partial_result.missing_information)
        self.assertNotIn("Unresponsive", partial_result.missing_information)

    def test_heart_rate_boundaries(self):
        signs = dict.fromkeys(RED_SIGNS, False)
        for rate, matches in [(49.9, True), (50, False), (150, False), (150.1, True)]:
            with self.subTest(rate=rate):
                result = evaluate(Assessment(19, signs, rate, False))
                self.assertEqual(result.rule_ids, ("R04",) if matches else ())
                if not matches:
                    self.assertEqual(result.outcome, "Professional review required")

    def test_concern_with_unknowns_requires_review(self):
        result = evaluate(Assessment(19, dict.fromkeys(RED_SIGNS), None, True))
        self.assertEqual(result.outcome, "Professional review required")
        self.assertEqual(result.rule_ids, ())
        self.assertEqual(result.suggested_priority, "Professional review required")
        self.assertEqual(result.missing_information, ("Unresponsive", "Stridor", "Heavy bleeding", "Heart rate"))
        self.assertIn("Missing observations:", result.explanation[1])
        self.assertNotIn("low", result.outcome.lower())

    def test_invalid_inputs(self):
        signs = dict.fromkeys(RED_SIGNS, False)
        for rate in [0, -1, float("inf"), float("nan"), True, "70"]:
            with self.subTest(rate=rate), self.assertRaises(ValueError):
                evaluate(Assessment(19, signs, rate, False))
        for assessment in [
            Assessment(-1, signs, 70, False),
            Assessment(12.5, signs, 70, False),
            Assessment(19, {}, 70, False),
            Assessment(19, dict.fromkeys(RED_SIGNS, 0), 70, False),
            Assessment(19, signs, 70, 1),
        ]:
            with self.subTest(assessment=assessment), self.assertRaises(ValueError):
                evaluate(assessment)


class AppTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        root = Path(workspace.name)
        shutil.copyfile(ROOT / "app.py", root / "app.py")
        self.csv = root / "data" / "patients.csv"
        self.csv.parent.mkdir()
        self.csv.write_bytes(RECORDS.encode("utf-8"))
        self.app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()

    def navigate(self, page):
        self.app.radio[0].set_value(page).run()
        self.assertFalse(self.app.exception)

    def select_patient(self, patient_id="MCGH-001"):
        self.navigate("Patient Assessment")
        self.app.selectbox[0].select(patient_id).run()
        self.assertFalse(self.app.exception)

    def result_contains(self, text):
        self.assertFalse(self.app.exception)
        self.assertTrue(any(text in item.value for item in self.app.markdown), text)

    def test_assessment_preserves_registration_identity(self):
        self.select_patient()
        self.app.button[0].click().run()
        self.result_contains("Insufficient information")
        self.app.selectbox[1].select("Yes")
        self.app.button[0].click().run()
        self.result_contains("Red criterion matched (simulation)")
        self.result_contains("https://cdn.who.int/")
        saved = pd.read_csv(self.csv)
        original = pd.read_csv(io.StringIO(RECORDS))
        for column in ("patient_id", "age", "presenting_concern", "arrival_time"):
            pd.testing.assert_series_equal(
                saved[column].astype(str).reset_index(drop=True),
                original[column].astype(str).reset_index(drop=True),
                check_names=False,
            )
        assessed = saved[saved["patient_id"].eq("MCGH-001")].iloc[0]
        self.assertEqual(assessed["review_status"], "Awaiting review")
        self.assertEqual(assessed["suggested_priority"], "High acuity resuscitation area (simulation)")
        untouched = saved[saved["patient_id"].eq("MCGH-002")].iloc[0]
        self.assertEqual(untouched["suggested_priority"], "Not assessed")
        self.app.selectbox[0].select("MCGH-002").run()
        self.assertFalse(any("Red criterion matched" in item.value for item in self.app.markdown))
        self.assertEqual(self.app.selectbox[1].value, "Unknown / not assessed")

    def test_validation_and_no_match_review(self):
        self.select_patient()
        for choice in self.app.selectbox[1:]:
            choice.select("No")
        self.app.number_input[0].set_value(0)
        self.app.button[0].click().run()
        self.assertIn("finite positive number", self.app.error[0].value)
        self.app.number_input[0].set_value(80)
        self.app.button[0].click().run()
        self.result_contains("Professional review required")

    def test_empty_and_ambiguous_records(self):
        self.csv.write_text(RECORDS.splitlines()[0] + "\n", encoding="utf-8")
        self.navigate("Patient Assessment")
        self.assertEqual(len(self.app.selectbox), 0)
        duplicate = RECORDS + RECORDS.splitlines()[1] + "\n"
        self.csv.write_text(duplicate, encoding="utf-8")
        self.app.run()
        self.assertNotIn("MCGH-001", self.app.selectbox[0].options)
        self.assertTrue(any("same patient ID" in item.value for item in self.app.warning))

    def test_missing_and_out_of_scope_age(self):
        fixture = RECORDS.replace("MCGH-001,25", "MCGH-001,").replace("MCGH-002,40", "MCGH-002,11")
        self.csv.write_text(fixture, encoding="utf-8")
        self.select_patient()
        self.assertEqual(len(self.app.number_input), 0)
        self.app.button[0].click().run()
        self.result_contains("Insufficient information")
        self.select_patient("MCGH-002")
        self.assertEqual(len(self.app.number_input), 0)
        self.app.button[0].click().run()
        self.result_contains("Professional review required")

    def test_existing_workflows(self):
        self.assertFalse(self.app.exception)
        self.assertEqual(str(self.app.metric[0].value), "3")
        self.navigate("Patient Registration")
        self.app.button[0].click().run()
        self.assertTrue(self.app.error)
        self.app.text_input[0].set_value("Simulated test registration")
        self.app.button[0].click().run()
        self.assertFalse(self.app.exception)
        saved = pd.read_csv(self.csv)
        expected = pd.DataFrame(
            [line.split(",") for line in RECORDS.splitlines()[1:]],
            columns=RECORDS.splitlines()[0].split(","),
        )
        pd.testing.assert_frame_equal(saved.iloc[:3].astype(str), expected)
        self.assertEqual(saved.iloc[3]["patient_id"], "MCGH-004")
        self.navigate("Patient Records")
        self.app.text_input[0].set_value("simulated TEST").run()
        self.assertEqual(str(self.app.metric[0].value), "1")
        self.assertEqual(len(self.app.get("download_button")), 1)
        self.app.selectbox[0].select("Awaiting review").run()
        self.assertEqual(str(self.app.metric[0].value), "1")
        self.app.text_input[0].set_value("[").run()
        self.assertFalse(self.app.exception)
        self.assertEqual(str(self.app.metric[0].value), "0")
        self.navigate("About the System")

    def test_registration_confirmation_opens_assessment(self):
        self.navigate("Patient Registration")
        self.app.text_input[0].set_value("Simulated confirmation case")
        self.app.button[0].click().run()
        self.assertFalse(self.app.exception)
        self.assertTrue(any("MCGH-004" in item.value for item in self.app.success))
        assess = next(button for button in self.app.button if button.label == "Assess this patient")
        assess.click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.radio[0].value, "Patient Assessment")
        self.assertEqual(self.app.selectbox[0].value, "MCGH-004")


if __name__ == "__main__":
    unittest.main()
