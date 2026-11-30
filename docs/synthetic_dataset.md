# Expanded synthetic demonstration dataset

This dataset is a simulated teaching set for the MCGH Patient Triage and Prioritisation IDSS. It is not a hospital extract, not a clinical validation sample, and not evidence of real operational performance.

The original demonstration files in `data/` are not modified. The expanded files live in `data/demo_expanded/` and are loaded only when `MCGH_DATA_DIR` points at that folder.

## How the records are produced

`scripts/generate_demo_data.py` builds a fixed scenario plan, creates simulated observations for that plan, and passes every assessment through `inference_engine.evaluate`. The saved outcome, priority, matched rules, explanation, missing observations, source, and knowledge-base version are the values returned by the engine. The generator stops if an observation pattern does not produce its planned outcome family. It does not replace an engine result to force a count.

The default settings are:

| Setting | Value |
| --- | --- |
| Random seed | `6401` |
| Reference date | 2026-11-29 |
| Simulation window | 2026-10-31 08:00 through 2026-11-29 18:00 |
| Knowledge-base version | `mcgh-iitt12-subset-1.0` |

The seed chooses which simulated professional is attached to each review. It does not change ages, signs, heart rates, or engine results. `--reference-date` moves the whole 30-day window so that it ends at 18:00 on the chosen date. The clinical scenario plan stays the same.

Regenerate from the project folder:

```powershell
.\.venv-py313\Scripts\python.exe scripts\generate_demo_data.py --output data\demo_expanded --seed 6401 --reference-date 2026-11-29
```

The script refuses to write the original `data/` directory.

## Actual record counts

These are the counts produced by seed 6401 and reference date 2026-11-29. They match the proposed demonstration targets. They are not hospital statistics.

| Record | Count |
| --- | --- |
| Simulated registrations | 100 |
| Patients with at least one assessment | 90 |
| Registrations with no assessment | 10 |
| Saved assessments | 120 |
| Reviewed assessments | 90 |
| Pending assessments | 30 |
| Latest pending assessments | 25 |
| Older pending assessments | 5 |
| Simulated professional profiles | 5 |
| Professional review records | 100 |
| Patients with two assessments | 30 |

`patients_backup.csv` is a generation-time copy of `patients.csv`. The application does not update that backup when a later registration is saved.

## Outcome distribution

Every count below was returned by the current inference engine.

| System outcome | Assessments | Share |
| --- | --- | --- |
| Red criterion matched (simulation) | 40 | 33.3% |
| Professional review required | 60 | 50.0% |
| Insufficient information | 20 | 16.7% |

The red group includes individual R01, R02, R03, and R04 matches, the strict boundaries at 49 and 151 bpm, and six assessments that match more than one supported rule. Heart rates of exactly 50 and 150 bpm stay in the professional-review group, because the current rule matches only a rate strictly below 50 or strictly above 150. Twelve assessments use an age below 12, so the adult chart is out of scope and the engine returns professional review without running the adult signs. Clinical-concern referrals and completed checks with no red match are also included.

Blank age was not used. The assessment screen takes age from the registration, so an assessment with no age would not be a normal saved record. Insufficient information is produced by unknown observations instead. That choice kept the 20 insufficient assessments inside the existing workflow.

## Professional reviews

Five fictional profiles are labelled as simulation identities: Hodan Ali, Amina Farah, Abdi Noor, Fartun Hassan, and Sahra Mohamed. Their roles are simulated triage nurse, medical officer, clinical officer, senior nurse, and nurse educator.

| Latest decision on a reviewed assessment | Assessments |
| --- | --- |
| Accept system suggestion | 65 (72.2% of 90) |
| Override suggestion | 25 (27.8% of 90) |

The denominator is the 90 reviewed assessments whose latest action is one of those two application actions. Ten assessments have two reviews. Counting review rows, rather than latest decisions, gives 70 acceptance rows and 30 override rows. The later row does not erase the earlier one, and neither row changes the stored system recommendation.

Override text is a synthetic workflow note. It is not a clinical justification, and a professional decision in this file is not a reference standard.

## Validation

`validate_tables` in the generator checks unique identifiers, schemas, registration and review links, reviewer identifiers, outcome and action values, timestamp order, knowledge-base version, preservation of the original recommendation, and latest-assessment status. It also replays every saved observation through the inference engine and compares the outcome, priority, rules, explanation, and missing observations. The generated dataset reported no discrepancies.

Malformed and ambiguous records remain in the automated test fixtures. They are not part of this demonstration set.

The application indicators were then compared with a separate count of the same CSV rows. That comparison is recorded in the Phase 7 verification notes and in `tests/test_synthetic_dataset.py`.

## Launch

Original dataset:

```powershell
Remove-Item Env:MCGH_DATA_DIR -ErrorAction SilentlyContinue
.\.venv-py313\Scripts\streamlit.exe run app.py --server.port=8501
```

Expanded dataset:

```powershell
$env:MCGH_DATA_DIR = "C:\Users\Yusuf\Documents\Projects\IntelligentDecisionSupportSystem\data\demo_expanded"
.\.venv-py313\Scripts\streamlit.exe run app.py --server.port=8507
```

The sidebar caption names the folder in use. Confirm that it reads `Simulation files: demo_expanded` before a demonstration. Copy the folder before any action that saves a registration, assessment, or review.

Screenshots from the expanded dataset, taken on 30 November 2026, are in `docs/phase7-verification/`:

- `phase7-dashboard.png`
- `phase7-registration.png`
- `phase7-assessment-result.png`
- `phase7-multiple-rules.png`
- `phase7-missing-information.png`
- `phase7-decision-acceptance.png`
- `phase7-decision-override.png`
- `phase7-review-queue.png`
- `phase7-patient-history.png`
- `phase7-analytics-overview.png`
- `phase7-outcome-distribution.png`
- `phase7-rule-activation.png`
- `phase7-review-completion.png`
- `phase7-missing-analysis.png`
- `phase7-filtered-analytics.png`

## Known limitations

- The counts describe this generated scenario plan only.
- Acceptance and override are workflow labels. They do not measure clinical accuracy.
- Rule activation counts must not be added together to recover the number of assessments, because six assessments match more than one rule.
- Pending elapsed time on the Analytics page uses the clock at the moment the page is opened.
- Some review intervals cross midnight or span more than one day so that the timing chart has more than one bin. Each review is still after its own assessment.
- MCGH-091 to MCGH-100 are the last registrations and have no assessment, so the final days of the window show arrivals without a new assessment. Assessment activity is concentrated earlier in the same 30 days.
- A different seed changes reviewer names only. It does not create a new clinical mix.
