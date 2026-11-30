# Demonstration scenario manifest

Use this manifest with the expanded dataset in `data/demo_expanded/`. The identifiers below belong to that dataset. They are simulated cases for a predictable live demonstration, not real patients or real clinician reviews.

Load the dataset on its own port before presenting:

```powershell
$env:MCGH_DATA_DIR = "C:\Users\Yusuf\Documents\Projects\IntelligentDecisionSupportSystem\data\demo_expanded"
.\.venv-py313\Scripts\streamlit.exe run app.py --server.port=8507
```

Confirm that the sidebar says `Simulation files: demo_expanded`. If a step will save a new registration or review, copy the folder first and point `MCGH_DATA_DIR` at the copy.

The rubric labels below are the criteria a presenter can illustrate. They are not a predicted mark.

## Scenario 1 — Registration followed by a new assessment

| Field | Detail |
| --- | --- |
| Identifier | S1 |
| Records | MCGH-001, assessment MCGH-A-001 |
| Starting conditions | Age 25, concern "Simulated unresponsiveness", arrived 2026-10-31 08:00 |
| Expected system outcome | Red criterion matched (simulation), rule R01 |
| Page | Patient Registration, then Patient Assessment |
| Steps | Open Patient Registration and locate MCGH-001. Open Patient Assessment, select MCGH-001, and read the saved result. |
| Expected behaviour | Arrival is 08:00 and the assessment is 08:30 on the same morning. The registration status is Reviewed because the latest assessment has a professional review. |
| Rubric criterion | Prototype Development; Presentation and Demonstration |

## Scenario 2 — An individual supported rule match

| Field | Detail |
| --- | --- |
| Identifier | S2 |
| Records | MCGH-001, MCGH-A-001 |
| Starting conditions | Unresponsive = Yes, Stridor = No, Heavy bleeding = No, heart rate 68, clinical concern = No |
| Expected system outcome | Red criterion matched (simulation). Suggested priority: High acuity resuscitation area (simulation). Matched rule: R01. Explanation: "Unresponsive was marked present." |
| Page | Patient Assessment |
| Steps | Select MCGH-001 and read the saved recommendation. |
| Expected behaviour | One rule is listed. The knowledge-base version is `mcgh-iitt12-subset-1.0`. No missing observations are listed. |
| Rubric criterion | Prototype Development; Data Analysis and Decision Logic |

## Scenario 3 — Multiple supported rule matches

| Field | Detail |
| --- | --- |
| Identifier | S3 |
| Records | MCGH-002, MCGH-A-002 |
| Starting conditions | Unresponsive = Yes and Heavy bleeding = Yes. Heart rate 72. |
| Expected system outcome | Red criterion matched (simulation). Rules R01 and R03. |
| Page | Patient Assessment |
| Steps | Select MCGH-002 and read the matched rule identifiers. |
| Expected behaviour | Both explanations are shown. The assessment is still one red outcome, so the two rule activations must not be added as if they were two assessments. |
| Rubric criterion | Data Analysis and Decision Logic; Prototype Development |

## Scenario 4 — Missing observations and insufficient information

| Field | Detail |
| --- | --- |
| Identifier | S4 |
| Records | MCGH-003, MCGH-A-003 |
| Starting conditions | Adult signs recorded as No, heart rate left unknown, clinical concern = No |
| Expected system outcome | Insufficient information. Suggested priority: No supported recommendation. Missing observation: Heart rate. |
| Page | Patient Assessment |
| Steps | Select MCGH-003 and read the missing-information line. |
| Expected behaviour | Unknown is not treated as No. The saved explanation says heart rate is unknown. |
| Rubric criterion | Prototype Development; System Evaluation and Testing |

## Scenario 5 — Professional review referral

| Field | Detail |
| --- | --- |
| Identifier | S5 |
| Records | MCGH-004, MCGH-A-004 |
| Starting conditions | All displayed adult checks completed, no red sign, clinical concern = Yes |
| Expected system outcome | Professional review required. No rule identifier. |
| Page | Patient Assessment |
| Steps | Select MCGH-004 and read the explanation. |
| Expected behaviour | The text says clinical concern is a prototype referral safeguard and is not an additional WHO rule. |
| Rubric criterion | Prototype Development; Data Analysis and Decision Logic |

## Scenario 6 — A pending assessment in the Review Queue

| Field | Detail |
| --- | --- |
| Identifier | S6 |
| Records | MCGH-006, MCGH-A-006 |
| Starting conditions | R01 assessment saved at 2026-11-01 13:45, with no professional review |
| Expected system outcome | Red criterion matched (simulation), still awaiting professional review |
| Page | Professional Review Queue |
| Steps | Open the queue and find MCGH-A-006. Use "Open for professional review" only on a disposable copy if the review will be saved. |
| Expected behaviour | The queue count is 25. MCGH-A-006 is included because it is that patient's latest assessment and it has no review. Older pending assessments are not promoted into this queue. |
| Rubric criterion | Prototype Development; Presentation and Demonstration |

## Scenario 7 — Professional acceptance with the original recommendation preserved

| Field | Detail |
| --- | --- |
| Identifier | S7 |
| Records | MCGH-001, MCGH-A-001, review MCGH-R-001 |
| Starting conditions | Scenario 2 has already been saved. Reviewer MCGH-P-002 accepted it at 2026-10-31 08:55. |
| Expected system outcome | The assessment outcome remains Red criterion matched (simulation). The final professional priority is the same high-acuity suggestion. |
| Page | Patient Assessment, decision comparison |
| Steps | Open MCGH-001 and read the original recommendation beside the professional decision. |
| Expected behaviour | The original outcome and priority on the review match the assessment. The assessment row was not rewritten. Acceptance is a simulated workflow label, not a statement of clinical correctness. |
| Rubric criterion | System Evaluation and Testing; Prototype Development |

## Scenario 8 — Professional override with the original recommendation preserved

| Field | Detail |
| --- | --- |
| Identifier | S8 |
| Records | MCGH-005, MCGH-A-005, review MCGH-R-005 |
| Starting conditions | R02 match, heart rate 84. One override review by MCGH-P-003. |
| Expected system outcome | The assessment remains Red criterion matched (simulation), priority High acuity resuscitation area (simulation). |
| Page | Patient Assessment, decision comparison |
| Steps | Open MCGH-005 and compare the original suggestion with the final priority. |
| Expected behaviour | The final priority is Professional review required. The comment is a simulated training note, not a clinical justification. The stored rule is still R02. |
| Rubric criterion | System Evaluation and Testing; Data Analysis and Decision Logic |

## Scenario 9 — Reassessment after an earlier professional review

| Field | Detail |
| --- | --- |
| Identifier | S9 |
| Records | MCGH-007, MCGH-A-007, MCGH-A-008 |
| Starting conditions | MCGH-A-007 at 2026-11-02 14:48 recorded heart rate 168 and was accepted. MCGH-A-008 at 2026-11-03 14:18 recorded heart rate 176 and has no review. |
| Expected system outcome | Both assessments return R04 and the high-acuity suggestion. Only MCGH-A-008 is awaiting review. |
| Page | Professional Review Queue and Patient Records |
| Steps | Search MCGH-007 in Patient Records. Confirm MCGH-A-008 is the current assessment and that it appears in the queue. |
| Expected behaviour | The earlier accepted assessment stays attached to its own review. It is not treated as the current assessment, and it is not counted as an older pending assessment. |
| Rubric criterion | Prototype Development; Data Analysis and Decision Logic |

## Scenario 10 — Patient history and timeline

| Field | Detail |
| --- | --- |
| Identifier | S10 |
| Records | MCGH-008, MCGH-A-009, MCGH-A-010, reviews MCGH-R-007 and MCGH-R-008 |
| Starting conditions | MCGH-A-009 matched R03. It was accepted at 16:16 and then overridden at 17:01 on 2026-11-02. MCGH-A-010 on 2026-11-03 found no red criterion and was accepted. |
| Expected system outcome | MCGH-A-009 remains Red criterion matched (simulation). Its latest professional priority is Professional review required. MCGH-A-010 remains Professional review required. |
| Page | Patient Records |
| Steps | Search MCGH-008 and read the timeline, then open the full assessment and review tables. |
| Expected behaviour | The timeline shows the first assessment, both reviews, and the later assessment in time order. The second review does not delete the first, and neither review changes the original R03 recommendation. |
| Rubric criterion | Prototype Development; Presentation and Demonstration |

## Scenario 11 — Managerial analytics and filtering

| Field | Detail |
| --- | --- |
| Identifier | S11 |
| Records | The full expanded dataset. Filter example: 2026-11-04. |
| Starting conditions | No outcome, review, rule, or missing-information filter. Queue count before filtering is 25. |
| Expected system outcome | Not a single assessment. The unfiltered view has 100 registrations, 90 assessed patients, 120 assessments, 40 red, 60 professional-review, and 20 insufficient. |
| Page | Analytics & Decision Support |
| Steps | Read the unfiltered cards. Set both date fields to 2026-11-04. Then clear the dates and choose the red outcome. |
| Expected behaviour | On 2026-11-04 the page shows 7 assessments and 4 registrations. The caption still reports 25 latest assessments in the unfiltered Review Queue. The red outcome filter shows 40 assessments while registered patients stay at 100. |
| Rubric criterion | Data Analysis and Decision Logic; Presentation and Demonstration |

## Scenario 12 — Analytical export

| Field | Detail |
| --- | --- |
| Identifier | S12 |
| Records | The unfiltered expanded dataset |
| Starting conditions | Analytics page with no filters |
| Expected system outcome | Not applicable. The export repeats the calculated indicators. |
| Page | Analytics & Decision Support |
| Steps | Download "Indicator summary" or "Assessment records". Open the file and compare the registered-patient and assessment counts with the cards on the page. |
| Expected behaviour | The indicator export shows 100 registered patients and 120 saved assessments. Those are the same figures as the on-screen cards. The file is a view of the simulated records, not a performance report. |
| Rubric criterion | Data Analysis and Decision Logic; System Evaluation and Testing |

## Other coverage used by the same dataset

The named cases above are the presentation path. The rest of the folder also contains individual R02, R03, and R04 matches, heart-rate boundaries, clinical concern with a missing heart rate, completed checks with no red match, ages under 12, unknown signs, ten registrations with no assessment, five older pending assessments, and reviews that accept after an earlier override. Those rows are listed in `data/demo_expanded/scenario_manifest.csv`.
