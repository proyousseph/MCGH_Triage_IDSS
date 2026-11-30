# Analytics and decision support

The analytics page summarises stored simulation records for academic administration. It does not change the clinical rules, replace the Review Queue, or rewrite historical CSV rows.

## Architecture

`storage.valid_review_pairs` is the shared definition of a valid professional review: the review row must cite both an assessment ID and a patient ID. `review_queue.py` uses those pairs for queue eligibility. `project_registration_summary` and `project_assessment_review_status` use them for the registration summary and assessment record status. `analytics.dashboard_figures` and `analytics.build_analysis` use the same pairs for the Dashboard and the Analytics & Decision Support page.

The Dashboard remains a short operational view. It counts registration rows, every saved assessment row, reviewed rows, all rows awaiting review, latest pending assessments, and older pending assessments. The detailed charts and rates are on the analytics page.

## Populations

| Population | What it counts |
| --- | --- |
| Registered patients | Registration rows. A date range uses arrival date. Outcome and review filters do not change it. |
| Eligible assessments | Saved rows with both a patient ID and an assessment ID. A repeated assessment ID contributes one row, and the extra row is reported. |
| Latest assessment | The latest assessment time for a patient, with file order breaking a tie. |
| Reviewed assessment | An eligible assessment with at least one valid review pair. |
| All pending assessments | Eligible assessments with no valid review pair, including older assessments. |
| Latest pending assessments | Patients whose latest assessment in the current view has no valid review. Without assessment filters, this is the Review Queue. |
| Older pending assessments | Pending assessments that are not the latest for that patient. They stay in history. |
| Valid review records | Review rows whose ID pair matches an assessment in the current view. |
| Latest valid decision | The latest parsable review time for an assessment, then the later file order. This is the acceptance and override population. |

## Filters

The date range limits registrations by arrival date and assessments by assessment date. An inverted range matches no rows and shows an error. Outcome, professional review status, rule identifier, and missing-information status then limit assessment indicators only. The outcome list is taken after the date range and before the other assessment filters, so selecting one outcome does not remove the other choices. Reset filters clears those controls.

The page also states the unfiltered Review Queue count. A filtered latest-pending count can differ from that queue, and the caption says so.

## Rates and timing

Assessment review completion rate is reviewed assessments divided by eligible assessments in the view. Acceptance and override rates use reviewed assessments whose latest action is acceptance or override. Review-record acceptance and override counts are labelled separately and are not the same denominator.

Missing-information rate uses assessments whose saved missing-information value is a valid list. An empty list is complete. Blank and malformed values are excluded and reported. Adult signs are not added when the saved list is empty, which is how an under-12 referral is stored.

Median and mean time to first review use the earliest valid review timestamp. Median pending elapsed time uses the analysis clock minus the assessment time. Missing, invalid, and negative intervals are excluded, and the excluded counts are shown. These are administrative simulation intervals, not clinical waiting times.

Rule frequencies count assessments containing each saved rule ID. One assessment can appear in more than one bar. The multiple-match count is the number of assessments with more than one rule, and it is not the sum of the bars.

Zero denominators display "Not available".

## Operational insights

Insights are sentences produced from the counts above. They report the queue backlog, older pending history, the most frequent missing observation in the view, and the number of latest override decisions. They do not introduce thresholds, severity scores, staffing prescriptions, or clinical recommendations.

## Data-quality safeguards

The calculation reports rows that lack identifiers, repeated assessment IDs, malformed rule or missing-information values, invalid timestamps, and review rows whose ID pair is not in the assessment history. It does not delete, overwrite, or repair those rows.

## Automated evaluation

On 30 November 2026, `.venv-py313` ran `python -m unittest discover -s tests`. The result was 54 tests, all passing, in 10.770 seconds. That run kept the previous 40 tests and added 14 analytics tests in `tests/test_analytics.py`. The suite checks valid review pairs, population counts, queue agreement, completion and decision rates, multiple reviews, rule overlap, missing information, out-of-scope observations, timing exclusions, date, outcome, and review-status filters, zero denominators, empty data, export values, dashboard and analytics rendering, and unchanged demonstration CSV files.

## Manual application verification

The page was opened in the running Streamlit application against a temporary fixture, not the demonstration CSV files. The fixture had seven registrations, one patient with no assessment, one patient with two assessments, three red-criterion assessments, three professional-review referrals, one insufficient-information assessment, one assessment matching two rules, three latest pending assessments, one older pending assessment, an acceptance followed by an override on one assessment, one mismatched review pair, one invalid assessment time, one negative review interval, and one malformed missing-information value.

Before any browser action, the expected unfiltered figures were calculated from those rows. The page displayed the same figures: 7 registered patients, 6 assessed patients, 7 saved assessments, 1 patient with repeated assessments, an average of 1.17, red-criterion assessments 3 (42.9%), referrals 3 (42.9%), insufficient information 1 (14.3%), one multiple-rule assessment, reviewed assessments 3, all pending 4, latest pending 3, older pending 1, 4 valid review records, completion 42.9%, accepted recommendations 2 (66.7%), overridden recommendations 1 (33.3%), missing-information rate 33.3%, complete observations 4, and a 40-minute median and mean time to first review. One review interval and one pending interval were excluded. At the verification clock the median pending elapsed time was 26 d 23 h. The queue caption reported 3 latest pending assessments and 1 older pending assessment.

Selecting the red-criterion outcome changed the view to 3 of 7 eligible assessments and 3 (100.0%) red-criterion assessments. Registered patients stayed at 7, and the queue caption stayed at 3 latest and 1 older.

Amina Hassan then accepted the system suggestion for MCGH-A-003. The stored outcome remained "Insufficient information" and the suggested priority remained "No supported recommendation". The older assessment MCGH-A-002 stayed pending. After returning to the unfiltered page, completion was 57.1%, latest pending assessments were 2, accepted recommendations were 3 (75.0%), and the queue caption was 2 latest and 1 older.

A second application with header-only CSV files rendered the analytics page without an exception. Registered patients were 0, the completion rate was "Not available", and the insight was "No simulated registrations or assessments are stored."

The five demonstration CSV files were hashed again after this walkthrough. Their SHA-256 values were unchanged.

## Decision comparison

The System–Professional Decision Comparison uses the latest valid acceptance or override for each reviewed assessment in the current view. The sample size and denominator are shown above the cross-tabulation of the original system suggestion and the final professional priority. Earlier reviews stay in the review history and are not added again. When fewer than 30 reviewed assessments are available, the page states that the comparison is descriptive and for demonstration only. Acceptance is not clinical correctness, and the recorded professional decision is not a validated reference standard. The comparison does not calculate sensitivity, specificity, or another diagnostic-performance measure.

## Consistency corrections

`record_quality.py` is the shared definition used by the Dashboard, Review Queue, Analytics, registration summary, and Patient Records.

Identical copies of an assessment ID keep the first row. An assessment ID with more than one patient, or with conflicting saved values, is excluded from every current-assessment interpretation and reported. The CSV is not repaired. A blank or malformed missing-information value is "Completeness cannot be assessed" everywhere; it is not read as complete information. A valid empty list remains complete applicable observations, including when adult signs are outside the assessment scope. Latest pending uses the actual latest assessment across all resolved records. A filter can hide that assessment, but it cannot present an older assessment as the current one.

## Known limitations

The analytics describe a simulation. They do not measure clinical accuracy, treatment delay, or staffing need. The Dashboard total still counts every saved assessment row, while reviewed, awaiting, and assessment rates use the resolved population. A row without both identifiers, an identical extra copy, or an ambiguous assessment ID can appear in the raw total and be excluded from a rate. The excluded-record table names only the categories found. Filters on the analytics page do not change the Review Queue. The decision comparison is descriptive. It is not an evaluation of diagnostic performance.

## Phase 6 automated evaluation

On 30 November 2026, `.venv-py313` ran `python -m unittest discover -s tests`. The result was 62 tests, all passing, in 11.540 seconds. That run kept the previous 54 tests and added 8 consistency tests in `tests/test_consistency.py`. Streamlit emitted its existing bare-mode `ScriptRunContext` warning during the application tests. There were no test failures.

## Phase 6 manual verification

The running application was opened against an isolated copy of the demonstration CSV files. The displayed dashboard was 8 registered patients, 5 total assessments, 5 reviewed, 0 awaiting review, 0 latest pending, and 0 older pending. MCGH-A-101 still showed the saved red-criterion outcome, rule R01, and the explanation that unresponsive was marked present. The Review Queue contained no latest pending assessments. Patient Records named MCGH-A-101 as the actual latest assessment and listed its professional review on the same assessment ID.

The decision comparison showed a sample of 5. Accepted recommendations were 4 (80.0%) and overridden recommendations were 1 (20.0%). The cross-tabulation was 3 high-acuity suggestions kept, 1 high-acuity suggestion changed to professional review, and 1 professional-review suggestion kept. Red-criterion outcomes were 3 accepted and 1 overridden. The professional-review outcome was 1 accepted and 0 overridden. The override row was MCGH-A-103 for MCGH-103. The page stated that the comparison is descriptive and for demonstration only. These figures match the independent calculation from the same rows.

A separate isolated copy with one conflicting duplicate of MCGH-A-101 and one blank missing-information value reported both problems, excluded the ambiguous ID from the current-assessment population, and left the CSV unrepaired. A narrow viewport stacked the dashboard cards and navigation buttons without hiding their labels. The five original demonstration CSV files were hashed after the walkthrough and were unchanged.
