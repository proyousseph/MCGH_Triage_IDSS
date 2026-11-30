# MCGH IDSS architecture and decision flows

These diagrams describe the implemented academic prototype. All data is simulated and stored locally as CSV.

## Use case diagram

```mermaid
flowchart LR
    reviewer([Academic reviewer / simulated professional])
    system((MCGH Patient Triage IDSS))
    reviewer -->|register patient| system
    reviewer -->|enter assessment| system
    reviewer -->|review recommendation| system
    reviewer -->|accept or override| system
    reviewer -->|search and export| system
    reviewer -->|work the review queue| system
```

## System architecture

```mermaid
flowchart TB
    ui[Streamlit interface]
    registration[Registration workflow]
    assessment[Assessment workflow]
    review[Professional review workflow]
    engine[Rule-based inference engine]
    kb[Versioned knowledge_base.py\nsource-linked IITT subset]
    storage[storage.py\ndefensive CSV persistence]
    patients[(data/patients.csv)]
    assessments[(data/assessments.csv)]
    reviews[(data/professional_reviews.csv)]
    backup[(data/patients_backup.csv\nprotected backup)]

    ui --> registration --> storage --> patients
    ui --> assessment --> engine
    engine --> kb
    assessment --> storage --> assessments
    ui --> review --> storage --> reviews
    ui --> storage
    backup -. never written by app .-> storage
```

## Data flow diagram

```mermaid
flowchart LR
    input[Simulated patient and observations]
    validation[Input validation]
    evaluate[Evaluate supported rules]
    explanation[Structured outcome, explanation, rule IDs, source]
    assessmentHistory[(Assessment history CSV)]
    professional[Simulated reviewer decision]
    reviewHistory[(Review history CSV)]

    input --> validation --> evaluate --> explanation --> assessmentHistory
    explanation --> professional --> reviewHistory
```

## Activity diagram

```mermaid
flowchart TD
    start([Start]) --> select[Select registered patient]
    select --> form[Enter signs, heart rate and concern]
    form --> valid{Input valid?}
    valid -- no --> error[Show validation error]
    error --> form
    valid -- yes --> decision[Run deterministic inference]
    decision --> save[Save original assessment and result]
    save --> review[Open professional review]
    review --> action{Accept or override?}
    action -->|Accept| accept[Record accepted original suggestion]
    action -->|Override| override[Record final priority and comment]
    accept --> history[Preserve review history]
    override --> history
    history --> end([End])
```

## Knowledge representation

The executable clinical rules live only in `knowledge_base.py`. Each active rule carries its identifier, name, human-readable condition, priority, explanation, source, version, and predicate. `inference_engine.py` evaluates those predicates in knowledge-base order. It does not keep a second copy of the thresholds. Age scope, the clinical-concern referral, and the insufficient-information outcome remain engine safeguards. They are not additional WHO rules. A missing observation is recorded as unknown, including when clinical concern produces the referral. Absence of a red-rule match does not produce a low-acuity priority.

## Professional review queue

The queue is an administrative workflow for this academic simulation. It does not schedule patients and it does not add a clinical priority score. Elapsed time is the difference between the application clock and the saved assessment timestamp. Its organisational use is to show the simulated service one current unreviewed assessment per patient, with the system outcome, matched rules, and missing information visible before a person records a decision.

Eligibility is implemented in `review_queue.py`:

1. Keep rows that have both a patient ID and an assessment ID.
2. For each patient, keep the latest assessment time. Equal times keep the later file order.
3. Keep that latest row only when no review cites both its assessment ID and the same patient ID.
4. Drop any duplicate assessment ID.

A review of an older assessment does not remove a newer one. A review whose patient ID or assessment ID does not match does not remove the row. An older assessment that is still pending stays in `assessments.csv`. It is not deleted, overwritten, or automatically reviewed. It is omitted from the queue because the newer assessment is the current decision point.

Opening a queue row sets the existing Patient Assessment page to that patient and assessment. Acceptance and override use the existing review validation. The original assessment recommendation is not rewritten. After the review is saved, the next queue render omits that latest assessment.

The queue cards count the rows shown after search, date, outcome, and missing-information filters. The denominator of every card is that shown row count. Red-criterion, professional-review referral, and insufficient-information cards split those rows by the saved system outcome.

The Dashboard counts a different population from the queue. Registered patients are registration rows. Total assessments, reviewed assessments, and all assessments awaiting review are every saved assessment row. A review is valid only when it cites both the assessment ID and the same patient ID. This corrects the earlier dashboard rule that treated a review as present when it cited the assessment ID alone. The correction is stated on the Dashboard. Older pending assessments remain in the all-assessments awaiting-review count and are excluded from the queue. Patient Records uses the registration summary, which follows the latest assessment and the same valid-review pair.

The default order is oldest assessment time first. The page can also sort by newest time or by elapsed time. Those controls do not create a clinical ranking.

## Phase 4 verification

On 29 November 2026, `.venv-py313` ran `python -m unittest discover -s tests -v`. The result was 40 tests, all passing, in 7.244 seconds. That run kept the original 26 tests and added 14 review-queue tests in `tests/test_review_queue.py`. The suite hashes the project `data` CSV files and fails if they change. They did not change.

The application walkthrough used an isolated copy of the demonstration CSVs selected with `MCGH_DATA_DIR`. The live project CSV files were not that server's data directory. After the walkthrough their SHA-256 hashes still matched the Phase 3 restored files. Screenshots of the queue, filters, opened assessment, professional review, and the empty queue are in `docs/phase4-verification/`.

The queue remains a simulation workflow. Elapsed time is not acuity. Only the latest assessment of each patient is queued. Older pending assessments stay in assessment history and are counted separately. The dashboard awaiting-review count still includes every saved assessment row.

## Analytics and decision support

`analytics.py` calculates the dashboard figures and the Analytics & Decision Support page from the same valid-review pairs. It does not change clinical rules and it does not rewrite historical rows. Data-quality problems, including malformed lists, missing identifiers, duplicate assessment IDs, and unmatched reviews, are reported and left in the CSV files.

The registration count uses registration rows and, when a date range is set, arrival date. Assessment indicators use eligible assessments after the date, outcome, review-status, rule, and missing-information filters. Eligible means both a patient ID and an assessment ID are present, with one row kept for a repeated assessment ID. Acceptance and override rates use the latest valid review action for each reviewed assessment. Review-record counts are labelled separately. Missing-information rates use the saved missing-information list and do not add adult signs to an out-of-scope assessment. Timing measures exclude missing, invalid, and negative intervals and report how many records were excluded. Those intervals are administrative simulation times.

The page states the unfiltered Review Queue count beside any filtered latest-pending count. Operational insights repeat those stored counts in sentences. They do not add thresholds, clinical recommendations, or staffing rules. The indicator definitions are in `docs/metric_dictionary.md`, and the calculation and evaluation notes are in `docs/analytics.md`.

## Decision flow

```mermaid
flowchart TD
    age{Age available and >= 12?}
    age -- no age --> insufficient[Insufficient information]
    age -- under 12 --> review[Professional review required\noutside chart scope]
    age -- yes --> red{Any supported red criterion matched?}
    red -- yes --> high[Red criterion matched\nHigh acuity resuscitation area (simulation)]
    red -- no --> concern{Clinical concern flagged?}
    concern -- yes --> review2[Professional review required\nprototype safeguard]
    concern -- no --> complete{All demonstrated fields complete?}
    complete -- no --> insufficient2[Insufficient information]
    complete -- yes --> review3[Professional review required\nfurther criteria need professional assessment]
```
