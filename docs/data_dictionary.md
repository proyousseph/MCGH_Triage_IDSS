# Data dictionary

The application stores simulated CSV tables. Column order follows `storage.py`. The original demonstration files are in `data/`. The expanded synthetic files are in `data/demo_expanded/` and use the same columns.

Empty strings mean the value was not recorded. `Yes`, `No`, and `Unknown / not assessed` are the only observation labels. `Unknown / not assessed` is not stored or interpreted as `No`.

## patients.csv

One row for each simulated registration.

| Column | Description |
| --- | --- |
| patient_id | Registration identifier, `MCGH-nnn` |
| age | Age in whole years recorded at registration |
| presenting_concern | Short simulated reason for the registration |
| arrival_time | Registration timestamp, `YYYY-MM-DD HH:MM:SS` |
| review_status | `Reviewed` when the patient's latest assessment has a review that cites both the assessment ID and the patient ID. Otherwise `Awaiting review`. |
| suggested_priority | System suggestion from the latest assessment. Registrations with no assessment use `Not assessed`. |

`patients_backup.csv` has the same columns. In the expanded dataset it is the registration snapshot taken when the files were generated. The application does not update the backup during ordinary registration.

## assessments.csv

One row for each saved assessment. A later professional review does not change these fields.

| Column | Description |
| --- | --- |
| assessment_id | Assessment identifier, `MCGH-A-nnn` |
| patient_id | Registration this assessment belongs to |
| assessment_time | Time the assessment was saved |
| age | Age supplied to the inference engine |
| unresponsive | R01 observation: `Yes`, `No`, or `Unknown / not assessed` |
| stridor | R02 observation |
| heavy_bleeding | R03 observation |
| heart_rate | Beats per minute, or blank when not recorded |
| clinical_concern | Prototype safeguard flag, using the same three labels |
| outcome | Engine result: `Red criterion matched (simulation)`, `Professional review required`, or `Insufficient information` |
| suggested_priority | Engine priority. This remains the original system suggestion. |
| rule_ids | JSON list of matched rule identifiers, in knowledge-base order |
| explanation | JSON list of engine explanation sentences |
| missing_information | JSON list of applicable observations that were not supplied. `[]` means the applicable observations were complete. |
| source_section | Section label returned with the decision |
| source_url | Source link stored with the decision |
| knowledge_base_version | `mcgh-iitt12-subset-1.0` for this prototype |
| professional_review_required | Whether the engine asked for professional review |
| record_status | `Reviewed` when a review cites this assessment and the same patient. Otherwise `Awaiting professional review`. |

## professional_reviews.csv

One row for each saved professional review. Several rows may cite the same assessment. The latest row by review time is the current decision. Earlier rows remain in the history.

| Column | Description |
| --- | --- |
| review_id | Review identifier, `MCGH-R-nnn` |
| assessment_id | Assessment being reviewed |
| patient_id | Patient identifier, which must match that assessment |
| review_time | Time the review was saved. It is after the assessment time. |
| reviewer_id | Simulated professional identifier |
| review_action | `Accept system suggestion` or `Override suggestion` |
| original_outcome | Copy of the assessment outcome at the time of review |
| original_priority | Copy of the system suggestion at the time of review |
| final_priority | Priority recorded by the simulated reviewer |
| review_comment | Synthetic workflow note. Not a clinical justification. |

## professionals.csv

| Column | Description |
| --- | --- |
| professional_id | Reviewer identifier, `MCGH-P-nnn` |
| full_name | Fictional name marked as a simulation identity in the expanded dataset |
| role | Simulated role |
| department | Simulated department |
| registration_time | Time the simulated profile was created |
| status | `Active` in the expanded dataset |

## Expanded-dataset files that the application does not read

| File | Description |
| --- | --- |
| scenario_manifest.csv | Scenario code, disposition, review plan, and named demonstration identifiers for each generated row |
| dataset_summary.json | Seed, reference window, independent counts, and the named-case index |

## Relationships

- Every assessment `patient_id` exists in `patients.csv`.
- Every review `assessment_id` and `patient_id` pair exists on one assessment row.
- Every review `reviewer_id` exists in `professionals.csv`.
- The latest assessment for a patient is the resolved row with the latest assessment time. A filter in Analytics does not change that choice.
- A pending assessment that is not the latest assessment is an older pending assessment. It stays out of the Professional Review Queue.

## Expanded dataset identifier ranges

| Table | Identifiers |
| --- | --- |
| Registrations | MCGH-001 to MCGH-100 |
| Assessments | MCGH-A-001 to MCGH-A-120 |
| Reviews | MCGH-R-001 to MCGH-R-100 |
| Professionals | MCGH-P-001 to MCGH-P-005 |

MCGH-091 to MCGH-100 have no assessment. The original demonstration files use a different identifier range and remain in `data/`.
