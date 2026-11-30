"""Administrative analytics for the simulated MCGH triage records.

Indicators describe stored simulation rows. They are not clinical accuracy,
treatment delay, or staffing measures. A valid professional review cites both
the assessment ID and the same patient ID.
"""

from __future__ import annotations

import json
from datetime import date, datetime

import altair as alt
import pandas as pd
import streamlit as st

from record_quality import (
    LABEL_COMPLETE,
    LABEL_MISSING,
    LABEL_NOT_ASSESSABLE,
    classify_missing_information,
    latest_assessments,
    outside_adult_scope,
    population_messages,
    resolve_assessments,
    text as _text,
)
from review_queue import build_review_queue, older_pending_assessments


NOT_AVAILABLE = "Not available"
ALL_OUTCOMES = "All outcomes"
ALL_REVIEW = "All review statuses"
ALL_RULES = "All rules"
ALL_MISSING = "All missing-information statuses"
MISSING_RECORDED = LABEL_MISSING
MISSING_NONE = LABEL_COMPLETE
MISSING_UNKNOWN = LABEL_NOT_ASSESSABLE
DEMONSTRATION_SAMPLE = 30
REVIEWED = "Reviewed"
AWAITING = "Awaiting review"
ACCEPT = "Accept system suggestion"
OVERRIDE = "Override suggestion"
RED_PREFIX = "Red"

FILTER_SCOPE = (
    "The date range limits registration indicators by arrival date and assessment "
    "indicators by assessment date. Outcome, review status, rule, and missing-information "
    "filters apply only to assessment indicators. They do not change the registered-patient count. "
    "A filter does not change which assessment is a patient's actual latest assessment. "
    "Review Queue totals shown for reconciliation ignore every filter on this page."
)

INSIGHT_SCOPE = (
    "Operational insights are deterministic statements about stored simulation records. "
    "They do not set managerial thresholds, clinical recommendations, severity scores, "
    "or staffing levels. Acceptance is not clinical accuracy, and an override is not a system error."
)

TIMING_SCOPE = (
    "These intervals are administrative simulation times. They are not clinical waiting "
    "times and they are not measures of treatment delay."
)

METRIC_DICTIONARY = [
    {
        "Indicator": "Registered patients",
        "Definition": "Registration rows stored for the simulation.",
        "Numerator": "Registration rows. A date range keeps rows whose arrival date is inside the range.",
        "Denominator": "Not a rate.",
        "Data source": "patients.csv",
        "Managerial purpose": "Shows how many simulated patients have been registered.",
        "Limitations": "Counts rows, so duplicate patient IDs are visible in the row count and reported. Assessment filters do not change it.",
    },
    {
        "Indicator": "Distinct assessed patients",
        "Definition": "Distinct patient IDs among eligible assessments in the current view.",
        "Numerator": "Distinct patient IDs on eligible assessments in the view.",
        "Denominator": "Not a rate.",
        "Data source": "assessments.csv",
        "Managerial purpose": "Shows how many patients have at least one saved assessment in the view.",
        "Limitations": "An assessment patient ID without a registration row is counted and reported as a data-quality issue.",
    },
    {
        "Indicator": "Total saved assessments",
        "Definition": "Eligible assessments in the current view. An eligible row has both a patient ID and an assessment ID. A repeated assessment ID is counted once.",
        "Numerator": "Eligible assessments in the view.",
        "Denominator": "Not a rate.",
        "Data source": "assessments.csv",
        "Managerial purpose": "Shows saved assessment activity after the current filters.",
        "Limitations": "This is not the registration count. Rows without both IDs stay in the CSV, are excluded here, and are reported.",
    },
    {
        "Indicator": "Patients with repeated assessments",
        "Definition": "Patients in the current view who have more than one distinct assessment ID.",
        "Numerator": "Patients with more than one assessment in the view.",
        "Denominator": "Not a rate.",
        "Data source": "assessments.csv",
        "Managerial purpose": "Shows reassessment activity.",
        "Limitations": "The Review Queue uses only the latest assessment. Older assessments remain in history.",
    },
    {
        "Indicator": "Average assessments per assessed patient",
        "Definition": "Eligible assessments in the view divided by distinct assessed patients in the view.",
        "Numerator": "Eligible assessments in the view.",
        "Denominator": "Distinct assessed patients in the view.",
        "Data source": "assessments.csv",
        "Managerial purpose": "Summarises how often assessed patients have more than one saved assessment.",
        "Limitations": "Not available when no patient has an assessment. Unassessed registrations are outside this average.",
    },
    {
        "Indicator": "Red-criterion assessments",
        "Definition": "Eligible assessments in the view whose saved outcome starts with Red.",
        "Numerator": "Assessments with a supported red-criterion outcome.",
        "Denominator": "Eligible assessments in the view.",
        "Data source": "assessments.csv outcome",
        "Managerial purpose": "Shows how often the rule base recorded a supported red criterion.",
        "Limitations": "A red match is not a diagnosis. The percentage is not clinical accuracy. Not available when the view has no eligible assessments.",
    },
    {
        "Indicator": "Professional-review referrals",
        "Definition": "Eligible assessments in the view whose saved outcome is exactly Professional review required.",
        "Numerator": "Assessments with that saved outcome.",
        "Denominator": "Eligible assessments in the view.",
        "Data source": "assessments.csv outcome",
        "Managerial purpose": "Shows how often the system referred the simulated case for a professional decision.",
        "Limitations": "Includes chart-scope referrals and the prototype clinical-concern safeguard. It is not a count of completed reviews.",
    },
    {
        "Indicator": "Insufficient-information assessments",
        "Definition": "Eligible assessments in the view whose saved outcome is exactly Insufficient information.",
        "Numerator": "Assessments with that saved outcome.",
        "Denominator": "Eligible assessments in the view.",
        "Data source": "assessments.csv outcome",
        "Managerial purpose": "Shows how often the system could not complete the supported checks from the saved information.",
        "Limitations": "This is not the count of individual missing observations. An assessment can list missing observations and still have another outcome.",
    },
    {
        "Indicator": "Assessments with multiple rule matches",
        "Definition": "Eligible assessments in the view whose saved rule list contains more than one rule ID.",
        "Numerator": "Assessments with more than one saved rule ID.",
        "Denominator": "Eligible assessments in the view.",
        "Data source": "assessments.csv rule_ids",
        "Managerial purpose": "Shows how often one assessment activates more than one supported rule.",
        "Limitations": "Rule-frequency bars overlap for these assessments and must not be added together.",
    },
    {
        "Indicator": "Reviewed assessments",
        "Definition": "Eligible assessments in the view with at least one valid professional review.",
        "Numerator": "Assessments with a review that cites both the assessment ID and the same patient ID.",
        "Denominator": "Not a rate. The completion rate uses this numerator.",
        "Data source": "assessments.csv and professional_reviews.csv",
        "Managerial purpose": "Shows how many saved assessments have a human decision on record.",
        "Limitations": "Several review records for one assessment count as one reviewed assessment.",
    },
    {
        "Indicator": "All pending assessments",
        "Definition": "Eligible assessments in the view with no valid professional review.",
        "Numerator": "Eligible assessments in the view that have no matching review pair.",
        "Denominator": "Not a rate.",
        "Data source": "assessments.csv and professional_reviews.csv",
        "Managerial purpose": "Shows the full simulated review backlog in the view, including older assessments.",
        "Limitations": "This count is larger than the Review Queue when an older assessment is still pending.",
    },
    {
        "Indicator": "Latest pending assessments",
        "Definition": "Actual latest assessments, across all resolved saved records, that remain in the current view and have no valid professional review.",
        "Numerator": "Current assessments in the view with no matching review pair.",
        "Denominator": "Not a rate.",
        "Data source": "assessments.csv and professional_reviews.csv",
        "Managerial purpose": "Matches the Review Queue when no assessment filter is applied.",
        "Limitations": "A filter that hides a newer assessment does not turn an older assessment into the current one. The page also states the unfiltered queue count.",
    },
    {
        "Indicator": "Older pending assessments",
        "Definition": "Pending assessments in the current view that are not the patient's actual latest assessment across all resolved records.",
        "Numerator": "Pending assessments in the view that are not the patient's current assessment.",
        "Denominator": "Not a rate.",
        "Data source": "assessments.csv and professional_reviews.csv",
        "Managerial purpose": "Shows history that the Review Queue leaves out.",
        "Limitations": "These rows are not deleted, overwritten, or automatically reviewed.",
    },
    {
        "Indicator": "Valid professional review records",
        "Definition": "Review rows that cite both IDs of an eligible assessment in the current view.",
        "Numerator": "Matching review rows.",
        "Denominator": "Not a rate.",
        "Data source": "professional_reviews.csv",
        "Managerial purpose": "Shows review activity, including more than one review of the same assessment.",
        "Limitations": "This is a review-record count. It uses a different denominator from reviewed assessments.",
    },
    {
        "Indicator": "Assessment review completion rate",
        "Definition": "Reviewed assessments divided by eligible assessments in the view, multiplied by 100.",
        "Numerator": "Distinct assessments with at least one valid review.",
        "Denominator": "Eligible saved assessments in the view.",
        "Data source": "assessments.csv and professional_reviews.csv",
        "Managerial purpose": "Shows the share of saved assessments that have a professional decision.",
        "Limitations": "Not available when the view has no eligible assessments. It is not a measure of clinical quality.",
    },
    {
        "Indicator": "Accepted recommendations",
        "Definition": "Reviewed assessments whose latest valid review action is Accept system suggestion.",
        "Numerator": "Assessments whose latest valid action is acceptance.",
        "Denominator": "Reviewed assessments whose latest valid action is acceptance or override.",
        "Data source": "professional_reviews.csv review_action",
        "Managerial purpose": "Shows how often the latest human decision kept the system suggestion.",
        "Limitations": "Not clinical accuracy. Earlier actions for the same assessment are excluded. Not available when the denominator is zero.",
    },
    {
        "Indicator": "Overridden recommendations",
        "Definition": "Reviewed assessments whose latest valid review action is Override suggestion.",
        "Numerator": "Assessments whose latest valid action is an override.",
        "Denominator": "Reviewed assessments whose latest valid action is acceptance or override.",
        "Data source": "professional_reviews.csv review_action",
        "Managerial purpose": "Shows how often the latest human decision changed the suggested priority.",
        "Limitations": "An override is not a system error. The original system recommendation stays on the assessment.",
    },
    {
        "Indicator": "Review-record acceptances",
        "Definition": "Valid review rows in the view whose action is Accept system suggestion. This is a review-record statistic.",
        "Numerator": "Matching review rows with an acceptance action.",
        "Denominator": "Valid review rows attached to assessments in the view.",
        "Data source": "professional_reviews.csv",
        "Managerial purpose": "Shows the history of acceptance actions, including earlier reviews of one assessment.",
        "Limitations": "Do not compare this record-level count with the assessment-level acceptance rate.",
    },
    {
        "Indicator": "Review-record overrides",
        "Definition": "Valid review rows in the view whose action is Override suggestion. This is a review-record statistic.",
        "Numerator": "Matching review rows with an override action.",
        "Denominator": "Valid review rows attached to assessments in the view.",
        "Data source": "professional_reviews.csv",
        "Managerial purpose": "Shows the history of override actions, including earlier reviews of one assessment.",
        "Limitations": "Do not compare this record-level count with the assessment-level override rate.",
    },
    {
        "Indicator": "Assessments with missing observations",
        "Definition": "Eligible assessments whose saved missing-information list contains at least one applicable observation.",
        "Numerator": "Assessments with a non-empty valid missing-information list.",
        "Denominator": "Assessments whose missing-information value is a valid list, including an empty list.",
        "Data source": "assessments.csv missing_information",
        "Managerial purpose": "Shows where the simulated record is incomplete.",
        "Limitations": "Adult signs are not treated as missing unless the saved list contains them. An under-12 referral stores an empty list because those signs are outside the adult chart. Blank and malformed values are excluded and reported.",
    },
    {
        "Indicator": "Assessment missing-information rate",
        "Definition": "Assessments with at least one missing applicable observation divided by assessments whose completeness can be assessed, multiplied by 100.",
        "Numerator": "Assessments with a non-empty valid missing-information list.",
        "Denominator": "Assessments with a valid missing-information list.",
        "Data source": "assessments.csv missing_information",
        "Managerial purpose": "Summarises incomplete simulated observations.",
        "Limitations": "Not available when no assessment has a valid missing-information list. It is not a clinical risk score.",
    },
    {
        "Indicator": "Assessments with complete observations",
        "Definition": "Eligible assessments whose saved missing-information value is a valid empty list.",
        "Numerator": "Assessments with a valid empty missing-information list.",
        "Denominator": "Assessments with a valid missing-information list.",
        "Data source": "assessments.csv missing_information",
        "Managerial purpose": "Shows assessments for which the saved applicable observations are complete.",
        "Limitations": "An empty list includes out-of-scope assessments where adult signs were not applicable. It does not mean every possible clinical observation was collected.",
    },
    {
        "Indicator": "Median time to first review",
        "Definition": "Median interval from assessment time to the earliest valid review timestamp for that assessment.",
        "Numerator": "Not a rate. The median of included intervals.",
        "Denominator": "Not a rate. Included intervals have two valid timestamps and a non-negative difference.",
        "Data source": "assessment_time and review_time",
        "Managerial purpose": "Describes the simulated administrative interval before the first recorded decision.",
        "Limitations": "Not a clinical waiting time or treatment delay. Missing, invalid, and negative intervals are excluded and counted.",
    },
    {
        "Indicator": "Mean time to first review",
        "Definition": "Mean interval from assessment time to the earliest valid review timestamp for that assessment.",
        "Numerator": "Not a rate. The mean of included intervals.",
        "Denominator": "Not a rate. The same included intervals as the median.",
        "Data source": "assessment_time and review_time",
        "Managerial purpose": "Describes the average simulated administrative interval before the first recorded decision.",
        "Limitations": "Not a clinical waiting time or treatment delay. Missing, invalid, and negative intervals are excluded and counted.",
    },
    {
        "Indicator": "Median pending elapsed time",
        "Definition": "Median interval from assessment time to the analysis clock for pending assessments in the view.",
        "Numerator": "Not a rate. The median of included pending intervals.",
        "Denominator": "Not a rate. Included intervals have a valid assessment time that is not after the clock.",
        "Data source": "assessment_time",
        "Managerial purpose": "Describes how long pending simulated assessments have been stored.",
        "Limitations": "Administrative elapsed time only. It is not acuity and it is not a clinical wait. Invalid and future timestamps are excluded and counted.",
    },
    {
        "Indicator": "Excluded review intervals",
        "Definition": "Reviewed assessments in the view left out of the time-to-first-review measures.",
        "Numerator": "Reviewed assessments with a missing, invalid, or negative interval.",
        "Denominator": "Not a rate.",
        "Data source": "assessment_time and review_time",
        "Managerial purpose": "Makes excluded timing records visible.",
        "Limitations": "The stored timestamps are not corrected.",
    },
    {
        "Indicator": "Excluded pending intervals",
        "Definition": "Pending assessments in the view left out of the pending elapsed-time measure.",
        "Numerator": "Pending assessments with a missing, invalid, or future assessment time.",
        "Denominator": "Not a rate.",
        "Data source": "assessment_time",
        "Managerial purpose": "Makes excluded pending timestamps visible.",
        "Limitations": "The stored timestamps are not corrected.",
    },
]


def _parse_list(value: object) -> tuple[str, ...] | None:
    """Return a string list. Blank and malformed values are not a list."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, list):
        return None
    return tuple(item for item in (_text(entry) for entry in parsed) if item)


def _percent(numerator: int, denominator: int) -> str:
    if denominator <= 0:
        return NOT_AVAILABLE
    return f"{(numerator / denominator) * 100:.1f}%"


def _average(numerator: int, denominator: int) -> str:
    if denominator <= 0:
        return NOT_AVAILABLE
    return f"{numerator / denominator:.2f}"


def format_interval(seconds: float | None) -> str:
    """Format a non-negative administrative interval. Excluded values are not formatted."""
    if seconds is None:
        return NOT_AVAILABLE
    try:
        if pd.isna(seconds):
            return NOT_AVAILABLE
    except TypeError:
        return NOT_AVAILABLE
    seconds = float(seconds)
    if seconds < 0:
        return NOT_AVAILABLE
    if seconds < 60:
        return "under 1 min"
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min"
    hours, remaining_minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {remaining_minutes} min"
    days, remaining_hours = divmod(hours, 24)
    return f"{days} d {remaining_hours} h"


def _empty_frame(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(columns=columns)


def _prepared_reviews(reviews: pd.DataFrame | None) -> pd.DataFrame:
    columns = ["assessment_id", "patient_id", "review_action", "final_priority", "review_comment", "review_time", "_time", "_order", "_valid_ids"]
    if reviews is None or reviews.empty:
        return _empty_frame(columns)
    frame = reviews.copy()
    frame["assessment_id"] = frame["assessment_id"].map(_text) if "assessment_id" in frame.columns else ""
    frame["patient_id"] = frame["patient_id"].map(_text) if "patient_id" in frame.columns else ""
    frame["review_action"] = frame["review_action"].map(_text) if "review_action" in frame.columns else ""
    frame["final_priority"] = frame["final_priority"].map(_text) if "final_priority" in frame.columns else ""
    frame["review_comment"] = frame["review_comment"].map(_text) if "review_comment" in frame.columns else ""
    frame["review_time"] = frame["review_time"].map(_text) if "review_time" in frame.columns else ""
    frame["_time"] = pd.to_datetime(frame["review_time"], errors="coerce", format="mixed")
    frame["_order"] = range(len(frame))
    frame["_valid_ids"] = frame["assessment_id"].ne("") & frame["patient_id"].ne("")
    return frame[columns]


def stored_data_issues(patients: pd.DataFrame | None, assessments: pd.DataFrame | None, reviews: pd.DataFrame | None) -> list[str]:
    """Describe stored rows that indicators cannot use. The CSVs are not changed."""
    issues: list[str] = []
    if patients is not None and not patients.empty and "patient_id" in patients.columns:
        ids = patients["patient_id"].map(_text)
        blank = int(ids.eq("").sum())
        if blank:
            issues.append(f"{blank} registration rows have no patient ID. They remain in the CSV and in the registration-row count.")
        repeated = int(ids[ids.ne("")].duplicated(keep=False).sum())
        if repeated:
            issues.append(f"{repeated} registration rows share a patient ID. The rows were not merged.")
        if "arrival_time" in patients.columns:
            invalid_arrivals = int(pd.to_datetime(patients["arrival_time"], errors="coerce", format="mixed").isna().sum())
            if invalid_arrivals:
                issues.append(f"{invalid_arrivals} registration rows have a missing or invalid arrival time.")
    if assessments is not None and not assessments.empty:
        issues.extend(population_messages(resolve_assessments(assessments)))
        if "assessment_time" in assessments.columns:
            invalid_times = int(pd.to_datetime(assessments["assessment_time"], errors="coerce", format="mixed").isna().sum())
            if invalid_times:
                noun = "assessment row has" if invalid_times == 1 else "assessment rows have"
                issues.append(f"{invalid_times} {noun} a missing or invalid assessment time.")
        if "missing_information" in assessments.columns:
            blank_missing = 0
            malformed_missing = 0
            for value in assessments["missing_information"].tolist():
                if _parse_list(value) is not None:
                    continue
                if _text(value):
                    malformed_missing += 1
                else:
                    blank_missing += 1
            if blank_missing == 1:
                issues.append("1 assessment has a blank missing-information value. Completeness cannot be assessed for it, and it is not treated as complete.")
            elif blank_missing:
                issues.append(f"{blank_missing} assessments have a blank missing-information value. Completeness cannot be assessed for them, and they are not treated as complete.")
            if malformed_missing:
                noun = "assessment has" if malformed_missing == 1 else "assessments have"
                issues.append(f"{malformed_missing} {noun} a malformed missing-information value. Completeness was not calculated for them.")
        if "rule_ids" in assessments.columns:
            malformed_rules = 0
            for value in assessments["rule_ids"].tolist():
                text = _text(value)
                if text and _parse_list(value) is None:
                    malformed_rules += 1
            if malformed_rules:
                noun = "assessment has" if malformed_rules == 1 else "assessments have"
                issues.append(f"{malformed_rules} {noun} a malformed rule-identifier value. No rule activation was counted for them.")
    prepared = _prepared_reviews(reviews)
    if not prepared.empty:
        incomplete = int((~prepared["_valid_ids"]).sum())
        if incomplete:
            issues.append(f"{incomplete} review rows do not cite both an assessment ID and a patient ID. They are not valid reviews.")
        if assessments is not None and not assessments.empty:
            eligible_ids = set(zip(
                assessments["patient_id"].map(_text) if "patient_id" in assessments.columns else [],
                assessments["assessment_id"].map(_text) if "assessment_id" in assessments.columns else [],
            ))
            unmatched = 0
            for assessment_id, patient_id, valid in zip(prepared["assessment_id"], prepared["patient_id"], prepared["_valid_ids"]):
                if valid and (patient_id, assessment_id) not in eligible_ids:
                    unmatched += 1
            if unmatched:
                noun = "review row cites" if unmatched == 1 else "review rows cite"
                verb = "It does" if unmatched == 1 else "They do"
                issues.append(f"{unmatched} {noun} an assessment and patient pair that is not in the assessment history. {verb} not review a stored assessment.")
    return issues


def _eligible_assessments(assessments: pd.DataFrame | None) -> pd.DataFrame:
    resolved = resolve_assessments(assessments).resolved
    if resolved.empty:
        return _empty_frame([] if assessments is None or assessments.empty else list(assessments.columns))
    return resolved.drop(columns=["_order"], errors="ignore").reset_index(drop=True)


def _attach_reviews(assessments: pd.DataFrame, reviews: pd.DataFrame | None) -> pd.DataFrame:
    frame = assessments.copy()
    if frame.empty:
        for column in ("rules", "rules_valid", "missing_labels", "completeness", "is_reviewed", "latest_action", "latest_priority", "latest_comment", "latest_review_time", "first_review_time", "review_record_count", "assessment_timestamp"):
            frame[column] = pd.Series(dtype="object")
        return frame
    rules: list[tuple[str, ...]] = []
    rules_valid: list[bool] = []
    missing_labels: list[tuple[str, ...] | None] = []
    completeness: list[str] = []
    for rule_value, missing_value in zip(
        frame["rule_ids"] if "rule_ids" in frame.columns else [None] * len(frame),
        frame["missing_information"] if "missing_information" in frame.columns else [None] * len(frame),
    ):
        parsed_rules = _parse_list(rule_value)
        rule_text = _text(rule_value)
        if not rule_text:
            rules.append(())
            rules_valid.append(True)
        elif parsed_rules is None:
            rules.append(())
            rules_valid.append(False)
        else:
            rules.append(parsed_rules)
            rules_valid.append(True)
        parsed_missing = _parse_list(missing_value)
        missing_labels.append(parsed_missing)
        completeness.append(classify_missing_information(missing_value))
    prepared = _prepared_reviews(reviews)
    latest_action: list[str] = []
    latest_priority: list[str] = []
    latest_comment: list[str] = []
    latest_time: list[object] = []
    first_time: list[object] = []
    review_counts: list[int] = []
    reviewed: list[bool] = []
    for assessment_id, patient_id in zip(frame["assessment_id"], frame["patient_id"]):
        matched = prepared[prepared["_valid_ids"] & prepared["assessment_id"].eq(assessment_id) & prepared["patient_id"].eq(patient_id)]
        review_counts.append(int(len(matched)))
        reviewed.append(not matched.empty)
        if matched.empty:
            latest_action.append("")
            latest_priority.append("")
            latest_comment.append("")
            latest_time.append(pd.NaT)
            first_time.append(pd.NaT)
            continue
        ordered = matched.sort_values(["_time", "_order"], na_position="first", kind="mergesort")
        latest = ordered.iloc[-1]
        timed = matched[matched["_time"].notna()].sort_values(["_time", "_order"], kind="mergesort")
        latest_action.append(_text(latest["review_action"]))
        latest_priority.append(_text(latest["final_priority"]))
        latest_comment.append(_text(latest["review_comment"]))
        latest_time.append(latest["_time"])
        first_time.append(timed.iloc[0]["_time"] if not timed.empty else pd.NaT)
    frame["rules"] = rules
    frame["rules_valid"] = rules_valid
    frame["missing_labels"] = missing_labels
    frame["completeness"] = completeness
    frame["is_reviewed"] = reviewed
    frame["latest_action"] = latest_action
    frame["latest_priority"] = latest_priority
    frame["latest_comment"] = latest_comment
    frame["latest_review_time"] = latest_time
    frame["first_review_time"] = first_time
    frame["review_record_count"] = review_counts
    frame["assessment_timestamp"] = pd.to_datetime(frame["assessment_time"], errors="coerce", format="mixed") if "assessment_time" in frame.columns else pd.NaT
    frame["review_status_label"] = frame["is_reviewed"].map({True: REVIEWED, False: AWAITING})
    frame["outcome_label"] = frame["outcome"].map(_text) if "outcome" in frame.columns else ""
    return frame


def _filter_registrations(patients: pd.DataFrame | None, date_from: date | None, date_to: date | None) -> pd.DataFrame:
    if patients is None or patients.empty:
        return _empty_frame([] if patients is None else list(patients.columns))
    if date_from is None and date_to is None:
        return patients.copy()
    if date_from is not None and date_to is not None and date_from > date_to:
        return patients.iloc[0:0].copy()
    frame = patients.copy()
    times = pd.to_datetime(frame["arrival_time"], errors="coerce", format="mixed") if "arrival_time" in frame.columns else pd.Series(pd.NaT, index=frame.index)
    mask = times.notna()
    if date_from is not None:
        mask &= times.dt.date.ge(date_from)
    if date_to is not None:
        mask &= times.dt.date.le(date_to)
    return frame.loc[mask].copy()


def _filter_assessments(
    assessments: pd.DataFrame,
    *,
    date_from: date | None,
    date_to: date | None,
    outcome: str,
    review_status: str,
    rule_id: str,
    missing_status: str,
) -> pd.DataFrame:
    frame = assessments.copy()
    if frame.empty:
        return frame
    if date_from is not None and date_to is not None and date_from > date_to:
        return frame.iloc[0:0].copy()
    times = frame["assessment_timestamp"]
    if date_from is not None:
        frame = frame[times.notna() & times.dt.date.ge(date_from)]
        times = frame["assessment_timestamp"]
    if date_to is not None:
        frame = frame[times.notna() & times.dt.date.le(date_to)]
    if outcome and outcome != ALL_OUTCOMES:
        frame = frame[frame["outcome_label"].eq(outcome)]
    if review_status and review_status != ALL_REVIEW:
        frame = frame[frame["review_status_label"].eq(review_status)]
    if rule_id and rule_id != ALL_RULES:
        frame = frame[frame["rules"].map(lambda rules: rule_id in rules)]
    if missing_status == MISSING_RECORDED:
        frame = frame[frame["completeness"].eq("missing")]
    elif missing_status == MISSING_NONE:
        frame = frame[frame["completeness"].eq("complete")]
    elif missing_status == MISSING_UNKNOWN:
        frame = frame[frame["completeness"].eq("not assessable")]
    return frame.copy()


def _count_frame(frame: pd.DataFrame, column: str, value_name: str) -> pd.DataFrame:
    if frame.empty:
        return _empty_frame([column, value_name])
    counts = frame[column].value_counts().rename(value_name).rename_axis(column).reset_index()
    return counts


def _timing_bins(seconds: pd.Series) -> pd.DataFrame:
    order = ["Under 1 hour", "1 hour to under 1 day", "1 day to under 7 days", "7 days or more"]
    if seconds.empty:
        return _empty_frame(["interval", "assessments"])

    def bucket(value: float) -> str:
        if value < 3600:
            return order[0]
        if value < 86400:
            return order[1]
        if value < 7 * 86400:
            return order[2]
        return order[3]

    labels = seconds.map(bucket)
    counts = labels.value_counts().reindex(order, fill_value=0)
    return counts.rename("assessments").rename_axis("interval").reset_index()


def _trend(times: pd.Series, value_name: str) -> pd.DataFrame:
    valid = times.dropna()
    if valid.empty:
        return _empty_frame(["date", value_name])
    dates = valid.dt.strftime("%Y-%m-%d")
    return dates.value_counts().sort_index().rename(value_name).rename_axis("date").reset_index()


class Analysis:
    """One calculated view of the stored simulation tables."""

    def __init__(self, **values: object) -> None:
        self.__dict__.update(values)

    def indicator_table(self) -> pd.DataFrame:
        values = {
            "Registered patients": (str(self.registered_patients), self.registered_patients, ""),
            "Distinct assessed patients": (str(self.assessed_patients), self.assessed_patients, ""),
            "Total saved assessments": (str(self.total_assessments), self.total_assessments, ""),
            "Patients with repeated assessments": (str(self.repeated_patients), self.repeated_patients, ""),
            "Average assessments per assessed patient": (self.average_assessments, self.total_assessments, self.assessed_patients),
            "Red-criterion assessments": (f"{self.red_count} ({self.red_percent})", self.red_count, self.total_assessments),
            "Professional-review referrals": (f"{self.referral_count} ({self.referral_percent})", self.referral_count, self.total_assessments),
            "Insufficient-information assessments": (f"{self.insufficient_count} ({self.insufficient_percent})", self.insufficient_count, self.total_assessments),
            "Assessments with multiple rule matches": (f"{self.multiple_rule_matches} ({self.multiple_rule_percent})", self.multiple_rule_matches, self.total_assessments),
            "Reviewed assessments": (str(self.reviewed), self.reviewed, ""),
            "All pending assessments": (str(self.pending), self.pending, ""),
            "Latest pending assessments": (str(self.latest_pending), self.latest_pending, ""),
            "Older pending assessments": (str(self.older_pending), self.older_pending, ""),
            "Valid professional review records": (str(self.valid_review_records), self.valid_review_records, ""),
            "Assessment review completion rate": (self.completion_rate, self.reviewed, self.total_assessments),
            "Accepted recommendations": (f"{self.accepted_count} ({self.accepted_percent})", self.accepted_count, self.decision_denominator),
            "Overridden recommendations": (f"{self.override_count} ({self.override_percent})", self.override_count, self.decision_denominator),
            "Review-record acceptances": (str(self.record_acceptances), self.record_acceptances, self.valid_review_records),
            "Review-record overrides": (str(self.record_overrides), self.record_overrides, self.valid_review_records),
            "Assessments with missing observations": (str(self.missing_assessments), self.missing_assessments, self.missing_denominator),
            "Assessment missing-information rate": (self.missing_rate, self.missing_assessments, self.missing_denominator),
            "Assessments with complete observations": (str(self.complete_assessments), self.complete_assessments, self.missing_denominator),
            "Median time to first review": (self.median_review, self.review_intervals_included, ""),
            "Mean time to first review": (self.mean_review, self.review_intervals_included, ""),
            "Median pending elapsed time": (self.median_pending, self.pending_intervals_included, ""),
            "Excluded review intervals": (str(self.review_intervals_excluded), self.review_intervals_excluded, ""),
            "Excluded pending intervals": (str(self.pending_intervals_excluded), self.pending_intervals_excluded, ""),
        }
        rows = []
        for item in METRIC_DICTIONARY:
            value, numerator, denominator = values[item["Indicator"]]
            rows.append({
                **item,
                "Value": value,
                "Numerator value": numerator,
                "Denominator value": denominator if denominator != "" else NOT_AVAILABLE,
            })
        return pd.DataFrame(rows)


def build_analysis(
    patients: pd.DataFrame | None,
    assessments: pd.DataFrame | None,
    reviews: pd.DataFrame | None,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    outcome: str = ALL_OUTCOMES,
    review_status: str = ALL_REVIEW,
    rule_id: str = ALL_RULES,
    missing_status: str = ALL_MISSING,
    now: datetime | None = None,
) -> Analysis:
    """Calculate the current analytical view without changing the stored tables."""
    clock = now or datetime.now()
    issues = stored_data_issues(patients, assessments, reviews)
    date_error = bool(date_from is not None and date_to is not None and date_from > date_to)
    registrations = _filter_registrations(patients, date_from, date_to)
    eligible = _attach_reviews(_eligible_assessments(assessments), reviews)
    view = _filter_assessments(
        eligible,
        date_from=date_from,
        date_to=date_to,
        outcome=outcome,
        review_status=review_status,
        rule_id=rule_id,
        missing_status=missing_status,
    )
    source = assessments if assessments is not None else pd.DataFrame()
    resolution = resolve_assessments(assessments)
    queue_latest = int(len(build_review_queue(source, reviews, clock)))
    queue_older = int(len(older_pending_assessments(source, reviews)))
    current_ids = set(latest_assessments(assessments)["assessment_id"].map(_text)) if not resolution.resolved.empty else set()
    if not view.empty:
        is_current = view["assessment_id"].map(_text).isin(current_ids)
        latest_pending = int((~view["is_reviewed"] & is_current).sum())
        older_pending = int((~view["is_reviewed"] & ~is_current).sum())
    else:
        latest_pending = 0
        older_pending = 0
    total = int(len(view))
    assessed_patients = int(view["patient_id"].nunique()) if total else 0
    repeated_patients = int(view.groupby("patient_id")["assessment_id"].nunique().gt(1).sum()) if total else 0
    outcomes = view["outcome_label"] if total else pd.Series(dtype="object")
    red_count = int(outcomes.str.startswith(RED_PREFIX).sum()) if total else 0
    referral_count = int(outcomes.eq("Professional review required").sum()) if total else 0
    insufficient_count = int(outcomes.eq("Insufficient information").sum()) if total else 0
    classified = red_count + referral_count + insufficient_count
    rule_rows: list[str] = []
    multiple_rule_matches = 0
    if total:
        for rules, valid in zip(view["rules"], view["rules_valid"]):
            if not valid:
                continue
            if len(rules) > 1:
                multiple_rule_matches += 1
            rule_rows.extend(rules)
    rule_frame = pd.Series(rule_rows).value_counts().rename("assessments").rename_axis("rule_id").reset_index() if rule_rows else _empty_frame(["rule_id", "assessments"])
    if not rule_frame.empty:
        rule_frame = rule_frame.sort_values(["assessments", "rule_id"], ascending=[False, True], kind="mergesort").reset_index(drop=True)
    reviewed = int(view["is_reviewed"].sum()) if total else 0
    pending = total - reviewed
    prepared = _prepared_reviews(reviews)
    if total and not prepared.empty:
        keys = set(zip(view["assessment_id"], view["patient_id"]))
        attached = prepared[prepared["_valid_ids"] & prepared.apply(lambda row: (row["assessment_id"], row["patient_id"]) in keys, axis=1)]
    else:
        attached = prepared.iloc[0:0]
    valid_review_records = int(len(attached))
    record_acceptances = int(attached["review_action"].eq(ACCEPT).sum()) if valid_review_records else 0
    record_overrides = int(attached["review_action"].eq(OVERRIDE).sum()) if valid_review_records else 0
    decision_actions = view.loc[view["is_reviewed"], "latest_action"] if total else pd.Series(dtype="object")
    accepted_count = int(decision_actions.eq(ACCEPT).sum()) if reviewed else 0
    override_count = int(decision_actions.eq(OVERRIDE).sum()) if reviewed else 0
    decision_denominator = accepted_count + override_count
    decision_excluded = reviewed - decision_denominator
    concordance = view[view["latest_action"].isin([ACCEPT, OVERRIDE])] if total else view.iloc[0:0].copy()
    if concordance.empty:
        concordance_table = _empty_frame(["Original system suggestion", "Final professional priority", "Number of reviewed assessments"])
        concordance_by_outcome = _empty_frame(["System-generated outcome", "Accepted", "Overridden"])
        concordance_reasons = _empty_frame(["assessment_id", "patient_id", "system_outcome", "original_suggestion", "final_priority", "recorded_reason"])
    else:
        counted = concordance.groupby(["suggested_priority", "latest_priority"], dropna=False).size().reset_index(name="Number of reviewed assessments")
        concordance_table = counted.rename(columns={"suggested_priority": "Original system suggestion", "latest_priority": "Final professional priority"})
        outcome_rows = []
        for outcome_name, group in concordance.groupby("outcome_label", dropna=False):
            outcome_rows.append({
                "System-generated outcome": outcome_name,
                "Accepted": int(group["latest_action"].eq(ACCEPT).sum()),
                "Overridden": int(group["latest_action"].eq(OVERRIDE).sum()),
            })
        concordance_by_outcome = pd.DataFrame(outcome_rows)
        reason_rows = concordance[concordance["latest_action"].eq(OVERRIDE)]
        concordance_reasons = reason_rows[["assessment_id", "patient_id", "outcome_label", "suggested_priority", "latest_priority", "latest_comment"]].rename(columns={
            "outcome_label": "system_outcome",
            "suggested_priority": "original_suggestion",
            "latest_priority": "final_priority",
            "latest_comment": "recorded_reason",
        }) if not reason_rows.empty else _empty_frame(["assessment_id", "patient_id", "system_outcome", "original_suggestion", "final_priority", "recorded_reason"])
    malformed_completeness = int(view["completeness"].eq("not assessable").sum()) if total else 0
    invalid_timestamps = int(view["assessment_timestamp"].isna().sum()) if total else 0
    mismatched_reviews = 0
    for issue in issues:
        if "not in the assessment history" in issue:
            mismatched_reviews = int(issue.split(" ", 1)[0])
    exclusion_rows = []
    for category, count, applies_to in (
        ("Missing identifiers", resolution.missing_identifier_count, "Eligible assessment population"),
        ("Identical duplicate rows", resolution.identical_extra_count, "Eligible assessment population; the first saved row is kept"),
        ("Ambiguous assessment IDs", resolution.ambiguous_row_count, "Review Queue, analytics, and the current assessment"),
        ("Completeness cannot be assessed", malformed_completeness, "Missing-information rate in this view"),
        ("Invalid timestamps", invalid_timestamps, "Time trends and administrative timing in this view"),
        ("Mismatched review relationships", mismatched_reviews, "Valid professional review records"),
    ):
        if count:
            exclusion_rows.append({"Exclusion": category, "Records": count, "Applies to": applies_to})
    exclusion_frame = pd.DataFrame(exclusion_rows) if exclusion_rows else _empty_frame(["Exclusion", "Records", "Applies to"])
    outside_scope = int(view.apply(outside_adult_scope, axis=1).sum()) if total else 0
    assessable = view[view["completeness"].ne("not assessable")] if total else view
    missing_rows = view[view["completeness"].eq("missing")] if total else view
    complete_rows = view[view["completeness"].eq("complete")] if total else view
    missing_denominator = int(len(assessable))
    missing_assessments = int(len(missing_rows))
    complete_assessments = int(len(complete_rows))
    missing_labels: list[str] = []
    if missing_assessments:
        for labels in missing_rows["missing_labels"]:
            missing_labels.extend(labels or ())
    missing_frame = pd.Series(missing_labels).value_counts().rename("assessments").rename_axis("observation").reset_index() if missing_labels else _empty_frame(["observation", "assessments"])
    if not missing_frame.empty:
        missing_frame = missing_frame.sort_values(["assessments", "observation"], ascending=[False, True], kind="mergesort").reset_index(drop=True)
    review_seconds = []
    review_excluded = 0
    if reviewed:
        reviewed_rows = view[view["is_reviewed"]]
        for started, first in zip(reviewed_rows["assessment_timestamp"], reviewed_rows["first_review_time"]):
            if pd.isna(started) or pd.isna(first):
                review_excluded += 1
                continue
            seconds = (pd.Timestamp(first).to_pydatetime().replace(tzinfo=None) - pd.Timestamp(started).to_pydatetime().replace(tzinfo=None)).total_seconds()
            if seconds < 0:
                review_excluded += 1
            else:
                review_seconds.append(seconds)
    pending_seconds = []
    pending_excluded = 0
    if pending:
        pending_rows = view[~view["is_reviewed"]]
        for started in pending_rows["assessment_timestamp"]:
            if pd.isna(started):
                pending_excluded += 1
                continue
            seconds = (clock.replace(tzinfo=None) - pd.Timestamp(started).to_pydatetime().replace(tzinfo=None)).total_seconds()
            if seconds < 0:
                pending_excluded += 1
            else:
                pending_seconds.append(seconds)
    review_series = pd.Series(review_seconds, dtype="float64")
    pending_series = pd.Series(pending_seconds, dtype="float64")
    outcome_frame = _count_frame(view, "outcome_label", "assessments") if total else _empty_frame(["outcome_label", "assessments"])
    if not outcome_frame.empty:
        outcome_frame = outcome_frame.rename(columns={"outcome_label": "outcome"})
    status_frame = pd.DataFrame({
        "status": [REVIEWED, AWAITING],
        "assessments": [reviewed, pending],
    })
    decision_frame = pd.DataFrame({
        "decision": [ACCEPT, OVERRIDE],
        "assessments": [accepted_count, override_count],
    })
    arrival_times = pd.to_datetime(registrations["arrival_time"], errors="coerce", format="mixed") if "arrival_time" in registrations.columns else pd.Series(dtype="datetime64[ns]")
    return Analysis(
        issues=issues,
        date_error=date_error,
        decision_excluded=decision_excluded,
        unclassified_outcomes=total - classified,
        registered_patients=int(len(registrations)),
        assessed_patients=assessed_patients,
        total_assessments=total,
        eligible_assessments=int(len(eligible)),
        repeated_patients=repeated_patients,
        average_assessments=_average(total, assessed_patients),
        red_count=red_count,
        red_percent=_percent(red_count, total),
        referral_count=referral_count,
        referral_percent=_percent(referral_count, total),
        insufficient_count=insufficient_count,
        insufficient_percent=_percent(insufficient_count, total),
        multiple_rule_matches=multiple_rule_matches,
        multiple_rule_percent=_percent(multiple_rule_matches, total),
        reviewed=reviewed,
        pending=pending,
        latest_pending=latest_pending,
        older_pending=older_pending,
        queue_latest_pending=queue_latest,
        queue_older_pending=queue_older,
        valid_review_records=valid_review_records,
        completion_rate=_percent(reviewed, total),
        accepted_count=accepted_count,
        accepted_percent=_percent(accepted_count, decision_denominator),
        override_count=override_count,
        override_percent=_percent(override_count, decision_denominator),
        decision_denominator=decision_denominator,
        record_acceptances=record_acceptances,
        record_overrides=record_overrides,
        missing_assessments=missing_assessments,
        missing_rate=_percent(missing_assessments, missing_denominator),
        missing_denominator=missing_denominator,
        complete_assessments=complete_assessments,
        median_review=format_interval(None if review_series.empty else float(review_series.median())),
        mean_review=format_interval(None if review_series.empty else float(review_series.mean())),
        review_intervals_included=int(len(review_series)),
        review_intervals_excluded=review_excluded,
        median_pending=format_interval(None if pending_series.empty else float(pending_series.median())),
        pending_intervals_included=int(len(pending_series)),
        pending_intervals_excluded=pending_excluded,
        outcome_frame=outcome_frame,
        rule_frame=rule_frame,
        missing_frame=missing_frame,
        status_frame=status_frame,
        decision_frame=decision_frame,
        timing_frame=_timing_bins(review_series),
        registration_trend=_trend(arrival_times, "registrations"),
        assessment_trend=_trend(view["assessment_timestamp"] if total else pd.Series(dtype="datetime64[ns]"), "assessments"),
        concordance_count=int(len(concordance)),
        concordance_table=concordance_table,
        concordance_by_outcome=concordance_by_outcome,
        concordance_reasons=concordance_reasons,
        concordance_ids=sorted(concordance["assessment_id"].map(_text).tolist()) if not concordance.empty else [],
        exclusion_frame=exclusion_frame,
        outside_scope=outside_scope,
        small_concordance_sample=int(len(concordance)) < DEMONSTRATION_SAMPLE,
        view=view,
        top_missing="" if missing_frame.empty else str(missing_frame.iloc[0]["observation"]),
        top_missing_count=0 if missing_frame.empty else int(missing_frame.iloc[0]["assessments"]),
    )


def dashboard_figures(patients: pd.DataFrame | None, assessments: pd.DataFrame | None, reviews: pd.DataFrame | None) -> dict[str, int]:
    """Operational counts for the dashboard.

    Total assessments counts every saved row. Reviewed and awaiting counts use
    the resolved population shared with the Review Queue.
    """
    registered = 0 if patients is None else int(len(patients))
    total = 0 if assessments is None or assessments.empty else int(len(assessments))
    from storage import valid_review_pairs
    eligible = resolve_assessments(assessments).resolved
    pairs = valid_review_pairs(reviews)
    reviewed = 0
    if not eligible.empty:
        assessment_ids = eligible["assessment_id"].map(_text)
        patient_ids = eligible["patient_id"].map(_text)
        reviewed = sum(bool(assessment_id and patient_id and (assessment_id, patient_id) in pairs) for assessment_id, patient_id in zip(assessment_ids, patient_ids))
    source = assessments if assessments is not None else pd.DataFrame()
    return {
        "registered_patients": registered,
        "total_assessments": total,
        "reviewed_assessments": int(reviewed),
        "all_pending_assessments": int(len(eligible) - reviewed),
        "latest_pending_assessments": int(len(build_review_queue(source, reviews))),
        "older_pending_assessments": int(len(older_pending_assessments(source, reviews))),
    }


def operational_insights(analysis: Analysis) -> list[str]:
    """Build deterministic statements from the calculated view."""
    messages: list[str] = []
    if analysis.eligible_assessments == 0 and analysis.registered_patients == 0 and not analysis.date_error:
        messages.append("No simulated registrations or assessments are stored.")
        return messages
    if analysis.date_error:
        messages.append("The selected date range is inverted, so no records are included.")
        return messages
    if analysis.eligible_assessments == 0:
        messages.append("No assessments have been saved. Registration counts remain separate from assessment counts.")
    elif analysis.total_assessments == 0:
        messages.append("No assessments match the current filters.")
    if analysis.queue_latest_pending == 1:
        messages.append("1 latest assessment is awaiting professional review in the Review Queue.")
    elif analysis.queue_latest_pending:
        messages.append(f"{analysis.queue_latest_pending} latest assessments are awaiting professional review in the Review Queue.")
    elif analysis.eligible_assessments:
        messages.append("No latest assessments are awaiting professional review.")
    if analysis.queue_older_pending == 1:
        messages.append("1 older pending assessment remains in assessment history and is excluded from the Review Queue. It has not been deleted or automatically reviewed.")
    elif analysis.queue_older_pending:
        messages.append(f"{analysis.queue_older_pending} older pending assessments remain in assessment history and are excluded from the Review Queue. They have not been deleted or automatically reviewed.")
    if analysis.latest_pending != analysis.queue_latest_pending or analysis.older_pending != analysis.queue_older_pending:
        messages.append(
            f"In the current filter, {analysis.latest_pending} actual latest assessments and {analysis.older_pending} older pending assessments are visible. "
            "An older assessment is not treated as the patient's current assessment."
        )
    if analysis.top_missing_count:
        observation_label = "assessment" if analysis.top_missing_count == 1 else "assessments"
        messages.append(f"The most frequently missing applicable observation in this view is {analysis.top_missing} ({analysis.top_missing_count} {observation_label}).")
    if analysis.override_count == 1:
        messages.append("1 reviewed assessment in this view has an override as its latest valid professional decision.")
    elif analysis.override_count:
        messages.append(f"{analysis.override_count} reviewed assessments in this view have an override as their latest valid professional decision.")
    if analysis.total_assessments and analysis.pending == 0:
        messages.append("No assessments in this view are awaiting professional review.")
    return messages


def _coerce_date(value: object) -> date | None:
    if value is None or value == ():
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _reset_analytics_filters() -> None:
    for key in ("analytics_date_from", "analytics_date_to", "analytics_outcome", "analytics_review_status", "analytics_rule", "analytics_missing"):
        st.session_state.pop(key, None)


def _definition(indicator: str) -> str:
    for item in METRIC_DICTIONARY:
        if item["Indicator"] == indicator:
            return item["Definition"]
    return ""


def _section_note(measure: str, calculation: str, use: str, limit: str) -> None:
    st.caption(f"Measures {measure}. Calculated as {calculation}. Supports {use}. Limitation: {limit}")


def _render_concordance(analysis: Analysis) -> None:
    st.markdown("### System–Professional Decision Comparison")
    _section_note(
        "descriptive agreement between the original system suggestion and the latest professional decision",
        "one latest valid acceptance or override for each reviewed assessment in this view",
        "administrative visibility of where simulated reviewers kept or changed the suggestion",
        "acceptance is not clinical correctness, and a professional decision is not a validated reference standard.",
    )
    sample = analysis.concordance_count
    st.caption(f"Sample size: {sample:,} reviewed assessments with a latest acceptance or override. Denominator for both proportions: {analysis.decision_denominator:,}.")
    if sample == 0:
        st.info("No reviewed assessments in this view have an acceptance or override, so no comparison can be calculated.", icon=":material/rule:")
        return
    if analysis.small_concordance_sample:
        st.warning(
            f"This comparison uses {sample:,} reviewed assessments. The result is descriptive and intended for demonstration only.",
            icon=":material/science:",
        )
    compared = st.columns(2)
    _metric(compared[0], "Accepted recommendations", f"{analysis.accepted_count:,} ({analysis.accepted_percent})")
    _metric(compared[1], "Overridden recommendations", f"{analysis.override_count:,} ({analysis.override_percent})")
    st.markdown("#### Original suggestion and final priority")
    st.caption("Each reviewed assessment is counted once, using its latest valid decision. Earlier reviews remain in the review history.")
    st.dataframe(analysis.concordance_table, hide_index=True, width="stretch", alt="Cross-tabulation of the original system suggestion and the final professional priority")
    st.markdown("#### Decisions by system-generated outcome")
    st.dataframe(analysis.concordance_by_outcome, hide_index=True, width="stretch", alt="Acceptance and override counts by system-generated outcome")
    st.markdown("#### Recorded override reasons")
    if analysis.concordance_reasons.empty:
        st.info("No override reasons are recorded in this view.", icon=":material/edit_note:")
    else:
        st.dataframe(analysis.concordance_reasons, hide_index=True, width="stretch", alt="Recorded reasons for overridden recommendations")
    st.caption("Reviewed assessment identifiers: " + ", ".join(analysis.concordance_ids) + ".")
    st.download_button(
        "Decision comparison",
        data=analysis.concordance_table.to_csv(index=False).encode("utf-8"),
        file_name="mcgh_decision_comparison.csv",
        mime="text/csv",
        key="export_mcgh_decision_comparison.csv",
        width="content",
    )


def _metric(column: st.delta_generator.DeltaGenerator, label: str, value: object) -> None:
    column.metric(label, value, help=_definition(label), border=True)


def _horizontal_bar(frame: pd.DataFrame, category: str, value: str, title: str, colors: dict[str, str] | None = None, sort: list[str] | str = "-x") -> alt.Chart:
    encoding = {
        "x": alt.X(f"{value}:Q", title="Records", scale=alt.Scale(domainMin=0)),
        "y": alt.Y(f"{category}:N", title=None, sort=sort),
        "tooltip": [alt.Tooltip(category, title=category.replace("_", " ").title()), alt.Tooltip(value, title="Records")],
    }
    chart = alt.Chart(frame).mark_bar(color="#1E5A8A")
    if colors:
        chart = alt.Chart(frame).mark_bar()
        encoding["color"] = alt.Color(
            f"{category}:N",
            scale=alt.Scale(domain=list(colors), range=list(colors.values())),
            legend=None,
        )
    return chart.encode(**encoding).properties(title=title, height=max(180, 52 * max(len(frame), 1)))


def _line_chart(frame: pd.DataFrame, value: str, title: str) -> alt.Chart:
    return alt.Chart(frame).mark_line(point=True, color="#1E5A8A").encode(
        x=alt.X("date:N", title="Date", sort=None),
        y=alt.Y(f"{value}:Q", title="Records", scale=alt.Scale(domainMin=0)),
        tooltip=["date", value],
    ).properties(title=title, height=220)


def _show_chart(chart: alt.Chart | None, empty_message: str) -> None:
    if chart is None:
        st.info(empty_message, icon=":material/bar_chart:")
        return
    st.altair_chart(chart, width="stretch")


def render_analytics(patients: pd.DataFrame, assessments: pd.DataFrame, reviews: pd.DataFrame, open_page, now: datetime | None = None) -> None:
    """Render the analytics page from the stored tables."""
    st.caption("These indicators summarise stored simulation records for academic administration. They are not clinical performance measures.")
    st.caption(FILTER_SCOPE)
    st.button("Reset filters", key="analytics_reset", on_click=_reset_analytics_filters)
    date_left, date_right = st.columns(2)
    with date_left:
        date_from = _coerce_date(st.date_input("Date from", value=None, key="analytics_date_from"))
    with date_right:
        date_to = _coerce_date(st.date_input("Date to", value=None, key="analytics_date_to"))
    dated = _filter_assessments(
        _attach_reviews(_eligible_assessments(assessments), reviews),
        date_from=date_from,
        date_to=date_to,
        outcome=ALL_OUTCOMES,
        review_status=ALL_REVIEW,
        rule_id=ALL_RULES,
        missing_status=ALL_MISSING,
    )
    outcome_options = [ALL_OUTCOMES]
    rule_options = [ALL_RULES]
    if not dated.empty:
        outcome_options.extend(sorted({value for value in dated["outcome_label"].tolist() if value}))
        rule_options.extend(sorted({rule for rules in dated["rules"] for rule in rules}))
    if st.session_state.get("analytics_outcome") not in outcome_options:
        st.session_state.pop("analytics_outcome", None)
    if st.session_state.get("analytics_rule") not in rule_options:
        st.session_state.pop("analytics_rule", None)
    filter_columns = st.columns(4)
    with filter_columns[0]:
        outcome = st.selectbox("System-generated outcome", outcome_options, key="analytics_outcome")
    with filter_columns[1]:
        review_status = st.selectbox("Professional review status", [ALL_REVIEW, REVIEWED, AWAITING], key="analytics_review_status")
    with filter_columns[2]:
        rule_id = st.selectbox("Rule identifier", rule_options, key="analytics_rule")
    with filter_columns[3]:
        missing_status = st.selectbox("Missing information status", [ALL_MISSING, MISSING_RECORDED, MISSING_NONE, MISSING_UNKNOWN], key="analytics_missing")
    analysis = build_analysis(
        patients,
        assessments,
        reviews,
        date_from=date_from,
        date_to=date_to,
        outcome=outcome,
        review_status=review_status,
        rule_id=rule_id,
        missing_status=missing_status,
        now=now,
    )
    if analysis.date_error:
        st.error("The start date is after the end date. Choose a start date on or before the end date.", icon=":material/error:")
    st.caption(f"Showing {analysis.total_assessments:,} of {analysis.eligible_assessments:,} eligible assessments. Registered patients in this date range: {analysis.registered_patients:,}.")
    st.caption(f"The Professional Review Queue contains {analysis.queue_latest_pending:,} latest pending assessments and excludes {analysis.queue_older_pending:,} older pending assessments. Those queue figures ignore the filters on this page.")
    if analysis.issues:
        st.markdown("### Stored data quality")
        st.caption("These issues were detected in the stored files. The files were not changed or repaired.")
        for issue in analysis.issues:
            st.warning(issue, icon=":material/warning:")
    else:
        st.caption("No stored data-quality issues were detected.")
    if not analysis.exclusion_frame.empty:
        st.markdown("#### Records excluded from a calculation")
        st.caption("Only the categories found in this analysis are shown. The CSV files were not changed, and a raw saved-row count can still include an excluded row.")
        st.dataframe(analysis.exclusion_frame, hide_index=True, width="stretch", alt="Records excluded from the named analytical calculation")

    st.markdown("### Patient and assessment activity")
    _section_note(
        "registration and saved assessment activity in the current view",
        "registration rows for the patient count, and resolved assessments for the assessment counts",
        "seeing how much simulated work has been recorded",
        "an outcome or review filter does not change the registered-patient count.",
    )
    activity = st.columns(3)
    _metric(activity[0], "Registered patients", f"{analysis.registered_patients:,}")
    _metric(activity[1], "Distinct assessed patients", f"{analysis.assessed_patients:,}")
    _metric(activity[2], "Total saved assessments", f"{analysis.total_assessments:,}")
    activity_more = st.columns(2)
    _metric(activity_more[0], "Patients with repeated assessments", f"{analysis.repeated_patients:,}")
    _metric(activity_more[1], "Average assessments per assessed patient", analysis.average_assessments)
    trend_left, trend_right = st.columns(2)
    with trend_left:
        st.markdown("#### Registration activity")
        st.caption("Registration rows by arrival date. Dates with no registrations are omitted rather than drawn as zero.")
        _show_chart(None if analysis.registration_trend.empty else _line_chart(analysis.registration_trend, "registrations", "Registrations by arrival date"), "No registration dates are available in this date range.")
    with trend_right:
        st.markdown("#### Assessment activity")
        st.caption("Eligible assessments in this view by assessment date. Invalid timestamps are omitted and reported above.")
        _show_chart(None if analysis.assessment_trend.empty else _line_chart(analysis.assessment_trend, "assessments", "Assessments by assessment date"), "No assessment dates are available in this view.")

    st.markdown("### System-generated outcomes")
    _section_note(
        "the saved result of the rule-based assessment",
        "counts and percentages of eligible assessments in this view",
        "seeing how often the simulation recorded a red match, a referral, or insufficient information",
        "these are system outputs, not confirmed clinical priorities.",
    )
    outcome_columns = st.columns(3)
    _metric(outcome_columns[0], "Red-criterion assessments", f"{analysis.red_count:,} ({analysis.red_percent})")
    _metric(outcome_columns[1], "Professional-review referrals", f"{analysis.referral_count:,} ({analysis.referral_percent})")
    _metric(outcome_columns[2], "Insufficient-information assessments", f"{analysis.insufficient_count:,} ({analysis.insufficient_percent})")
    if analysis.unclassified_outcomes:
        st.caption(f"{analysis.unclassified_outcomes:,} assessments have another saved outcome. They remain in the percentage denominator.")
    outcome_chart = analysis.outcome_frame.copy()
    if not outcome_chart.empty:
        outcome_chart["label"] = outcome_chart["outcome"].replace({
            "Red criterion matched (simulation)": "Red criterion",
            "Professional review required": "Professional review",
            "Insufficient information": "Insufficient",
        })
    _show_chart(
        None if outcome_chart.empty else _horizontal_bar(outcome_chart, "label", "assessments", "System-generated outcomes", {
            "Red criterion": "#8B1E1E",
            "Professional review": "#8A5A00",
            "Insufficient": "#52677D",
        }),
        "No system-generated outcomes are available in this view.",
    )

    st.markdown("### Rule activation")
    _section_note(
        "how often each saved rule identifier appears",
        "one count for each rule on an assessment, so one assessment can add to more than one bar",
        "seeing which supported rules are activated in the simulation",
        "the bars overlap and must not be added together.",
    )
    st.metric("Assessments with multiple rule matches", f"{analysis.multiple_rule_matches:,} ({analysis.multiple_rule_percent})", help=_definition("Assessments with multiple rule matches"), border=True)
    _show_chart(None if analysis.rule_frame.empty else _horizontal_bar(analysis.rule_frame, "rule_id", "assessments", "Matched rule frequency"), "No rule activations are recorded in this view.")

    st.markdown("### Professional review")
    _section_note(
        "whether saved assessments have a valid professional decision",
        "a review counts only when it cites both the assessment ID and the same patient ID; acceptance and override use the latest such decision",
        "seeing the simulated review backlog and how often the latest decision kept or changed the suggestion",
        "review-record counts use a different denominator and are labelled separately. Latest pending means the actual current assessment, not the latest row left inside a filter.",
    )
    review_columns = st.columns(4)
    _metric(review_columns[0], "Reviewed assessments", f"{analysis.reviewed:,}")
    _metric(review_columns[1], "All pending assessments", f"{analysis.pending:,}")
    _metric(review_columns[2], "Latest pending assessments", f"{analysis.latest_pending:,}")
    _metric(review_columns[3], "Older pending assessments", f"{analysis.older_pending:,}")
    rate_columns = st.columns(2)
    _metric(rate_columns[0], "Valid professional review records", f"{analysis.valid_review_records:,}")
    _metric(rate_columns[1], "Assessment review completion rate", analysis.completion_rate)
    decision_columns = st.columns(2)
    _metric(decision_columns[0], "Accepted recommendations", f"{analysis.accepted_count:,} ({analysis.accepted_percent})")
    _metric(decision_columns[1], "Overridden recommendations", f"{analysis.override_count:,} ({analysis.override_percent})")
    if analysis.decision_excluded:
        st.caption(f"{analysis.decision_excluded:,} reviewed assessments have a latest action other than acceptance or override. They are excluded from the acceptance and override rates.")
    record_columns = st.columns(2)
    _metric(record_columns[0], "Review-record acceptances", f"{analysis.record_acceptances:,}")
    _metric(record_columns[1], "Review-record overrides", f"{analysis.record_overrides:,}")
    chart_left, chart_right = st.columns(2)
    with chart_left:
        _show_chart(_horizontal_bar(analysis.status_frame, "status", "assessments", "Reviewed and pending assessments", {"Reviewed": "#17633A", "Awaiting review": "#8A5A00"}, [REVIEWED, AWAITING]) if analysis.total_assessments else None, "No assessments are available for review status.")
    with chart_right:
        _show_chart(_horizontal_bar(analysis.decision_frame, "decision", "assessments", "Latest professional decision", {"Accept system suggestion": "#17633A", "Override suggestion": "#1E5A8A"}, [ACCEPT, OVERRIDE]) if analysis.decision_denominator else None, "No reviewed assessments in this view have an acceptance or override as their latest decision.")

    _render_concordance(analysis)

    st.markdown("### Information completeness")
    _section_note(
        "whether the saved list of applicable observations is complete",
        "a valid empty list is complete, a non-empty list is missing information, and a blank or malformed value cannot be assessed",
        "seeing which simulated observations were not recorded",
        "observations outside the assessment scope are not added, and a blank value is not treated as complete information.",
    )
    if analysis.outside_scope:
        scope_label = "assessment is" if analysis.outside_scope == 1 else "assessments are"
        st.caption(f"{analysis.outside_scope:,} {scope_label} outside the adult chart scope in this view. Adult signs were not counted as missing unless the saved list names them.")
    completeness_columns = st.columns(3)
    _metric(completeness_columns[0], "Assessments with missing observations", f"{analysis.missing_assessments:,}")
    _metric(completeness_columns[1], "Assessment missing-information rate", analysis.missing_rate)
    _metric(completeness_columns[2], "Assessments with complete observations", f"{analysis.complete_assessments:,}")
    _show_chart(None if analysis.missing_frame.empty else _horizontal_bar(analysis.missing_frame, "observation", "assessments", "Missing applicable observations"), "No applicable missing observations are recorded in this view.")

    st.markdown("### Administrative review timing")
    _section_note(
        "the stored interval between an assessment and its first valid review, and the elapsed time of pending assessments",
        "median and mean of non-negative intervals with usable timestamps",
        "seeing the simulated administrative pace of review",
        TIMING_SCOPE,
    )
    timing_columns = st.columns(3)
    _metric(timing_columns[0], "Median time to first review", analysis.median_review)
    _metric(timing_columns[1], "Mean time to first review", analysis.mean_review)
    _metric(timing_columns[2], "Median pending elapsed time", analysis.median_pending)
    excluded_columns = st.columns(2)
    _metric(excluded_columns[0], "Excluded review intervals", f"{analysis.review_intervals_excluded:,}")
    _metric(excluded_columns[1], "Excluded pending intervals", f"{analysis.pending_intervals_excluded:,}")
    st.caption(f"Included time-to-first-review intervals: {analysis.review_intervals_included:,}. Included pending intervals: {analysis.pending_intervals_included:,}.")
    _show_chart(
        None if analysis.review_intervals_included == 0 else _horizontal_bar(analysis.timing_frame, "interval", "assessments", "Time to first valid review", sort=["Under 1 hour", "1 hour to under 1 day", "1 day to under 7 days", "7 days or more"]),
        "No valid non-negative review intervals are available in this view.",
    )

    st.markdown("### Operational insights")
    _section_note(
        "statements produced from the counts above",
        "fixed sentences that repeat a count only when that count is greater than zero",
        "pointing an administrator to the queue, older history, missing observations, or overrides",
        INSIGHT_SCOPE,
    )
    messages = operational_insights(analysis)
    if messages:
        st.markdown("\n".join(f"- {message}" for message in messages))
    if analysis.queue_latest_pending and open_page is not None:
        st.button("Open Professional Review Queue", type="primary", key="analytics_open_queue", on_click=open_page, args=("Professional Review Queue",), icon=":material/queue:")

    with st.expander("Metric dictionary"):
        st.caption("Every indicator uses the numerator and denominator below. A percentage displays Not available when its denominator is zero.")
        st.dataframe(pd.DataFrame(METRIC_DICTIONARY), hide_index=True, width="stretch", alt="Metric dictionary for the simulated analytics indicators")

    st.markdown("### Export")
    st.caption("Each file uses the same current view as the indicators above.")
    summary = analysis.indicator_table()
    review_export = analysis.view[["assessment_id", "patient_id", "assessment_time", "review_status_label", "latest_action", "latest_priority", "review_record_count"]].copy() if analysis.total_assessments else _empty_frame(["assessment_id", "patient_id", "assessment_time", "review_status_label", "latest_action", "latest_priority", "review_record_count"])
    assessment_export = analysis.view.drop(columns=[column for column in ("rules", "rules_valid", "missing_labels", "assessment_timestamp") if column in analysis.view.columns], errors="ignore") if analysis.total_assessments else _empty_frame(["assessment_id", "patient_id"])
    exports = st.columns(5)
    export_files = [
        ("Assessment records", assessment_export, "mcgh_analytical_assessments.csv"),
        ("Indicator summary", summary, "mcgh_indicator_summary.csv"),
        ("Rule frequencies", analysis.rule_frame, "mcgh_rule_frequencies.csv"),
        ("Professional review summary", review_export, "mcgh_review_summary.csv"),
        ("Missing-information summary", analysis.missing_frame, "mcgh_missing_information.csv"),
    ]
    for column, (label, frame, file_name) in zip(exports, export_files):
        with column:
            st.download_button(label, data=frame.to_csv(index=False).encode("utf-8"), file_name=file_name, mime="text/csv", key=f"export_{file_name}", width="stretch")
