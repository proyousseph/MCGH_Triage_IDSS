"""Administrative queue of the latest simulated assessment awaiting review.

The queue is an academic workflow. It is not a clinically validated scheduling
or prioritisation system, and elapsed time is not a clinical acuity score.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Callable

import pandas as pd
import streamlit as st

from record_quality import (
    LABEL_COMPLETE,
    LABEL_MISSING,
    LABEL_NOT_ASSESSABLE,
    latest_assessments as resolved_latest_assessments,
    missing_information_label,
    population_messages,
    resolve_assessments,
)
from storage import valid_review_pairs


PENDING_STATUS = "Awaiting professional review"
ALL_OUTCOMES = "All outcomes"
ALL_MISSING = "All missing-information statuses"
MISSING_RECORDED = LABEL_MISSING
MISSING_NONE = LABEL_COMPLETE
MISSING_UNKNOWN = LABEL_NOT_ASSESSABLE
SORT_OLDEST = "Assessment time, oldest first"
SORT_NEWEST = "Assessment time, newest first"
SORT_LONGEST_WAIT = "Elapsed time, longest waiting first"
SORT_SHORTEST_WAIT = "Elapsed time, shortest waiting first"
DEFAULT_SORT = SORT_OLDEST
SORT_OPTIONS = (SORT_OLDEST, SORT_NEWEST, SORT_LONGEST_WAIT, SORT_SHORTEST_WAIT)

ELIGIBILITY_SUMMARY = (
    "A row is eligible when it is the patient's actual latest resolved assessment and "
    "no professional review cites both that assessment ID and the same patient ID. "
    "An older review does not review a newer assessment. A review with a mismatched "
    "patient or assessment ID does not remove the row. Identical copies of one assessment "
    "count once. An assessment ID linked to more than one patient, or to conflicting saved "
    "values, is excluded and reported; the CSV is not changed. Date and outcome filters "
    "hide queue rows. They do not make an older assessment the current one. Older pending "
    "assessments stay in history and are not deleted or automatically reviewed."
)

INDICATOR_SUMMARY = (
    "Every card uses the same denominator: the queue rows shown after the current "
    "search, date, outcome, and missing-information filters. Before any filter, the "
    "population is the eligible latest assessment of each patient. Red-criterion, "
    "professional-review referral, and insufficient-information cards partition that "
    "shown population by the saved system outcome. They are administrative counts, "
    "not clinical priority scores."
)

DASHBOARD_DISTINCTION = (
    "The Dashboard total counts every saved assessment row. Reviewed assessments and "
    "all assessments awaiting review use the same resolved population as this queue: "
    "rows with both IDs, one row for an identical duplicate, and no ambiguous assessment ID. "
    "A review is valid only when it cites both the assessment ID and the same patient ID. "
    "This queue counts one actual latest assessment per patient. Patient Records uses that "
    "same current assessment. A blank or malformed missing-information value is "
    "completeness that cannot be assessed, not a complete record."
)


def _text(value: object) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except TypeError:
        pass
    text = str(value).strip()
    return "" if text.lower() == "nan" else text


def _json_list(value: object) -> list[str]:
    text = _text(value)
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [item for item in (_text(entry) for entry in parsed) if item]


def _with_order(assessments: pd.DataFrame) -> pd.DataFrame:
    frame = assessments.copy()
    frame["_time"] = pd.to_datetime(frame["assessment_time"], errors="coerce", format="mixed")
    frame["_order"] = range(len(frame))
    return frame.sort_values(["_time", "_order"], na_position="first", kind="mergesort")


def _normalize_ids(assessments: pd.DataFrame) -> pd.DataFrame:
    frame = assessments.copy()
    frame["patient_id"] = frame["patient_id"].map(_text) if "patient_id" in frame.columns else ""
    frame["assessment_id"] = frame["assessment_id"].map(_text) if "assessment_id" in frame.columns else ""
    return frame[frame["patient_id"].ne("") & frame["assessment_id"].ne("")].copy()


def latest_assessments(assessments: pd.DataFrame | None) -> pd.DataFrame:
    """One resolved row per patient: the latest timestamp, then the latest file order."""
    return resolved_latest_assessments(assessments)


def assessment_is_pending(row: pd.Series, review_pairs: set[tuple[str, str]]) -> bool:
    assessment_id = _text(row.get("assessment_id"))
    patient_id = _text(row.get("patient_id"))
    if not assessment_id or not patient_id:
        return False
    return (assessment_id, patient_id) not in review_pairs


def missing_information_status(value: object) -> str:
    return missing_information_label(value)


def format_elapsed(assessment_time: object, now: datetime) -> tuple[str, float | None]:
    """Return a readable elapsed time and the raw seconds used for sorting."""
    parsed = pd.to_datetime(assessment_time, errors="coerce")
    if pd.isna(parsed):
        return "Unavailable", None
    parsed = parsed.to_pydatetime().replace(tzinfo=None)
    seconds = (now.replace(tzinfo=None) - parsed).total_seconds()
    if seconds < 0:
        return "Assessment time is ahead of the clock", seconds
    if seconds < 60:
        return "under 1 min", seconds
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min", seconds
    hours, remaining_minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {remaining_minutes} min", seconds
    days, remaining_hours = divmod(hours, 24)
    return f"{days} d {remaining_hours} h", seconds


def _rule_label(value: object) -> str:
    rules = _json_list(value)
    return ", ".join(rules) if rules else "none"


def build_review_queue(
    assessments: pd.DataFrame | None,
    reviews: pd.DataFrame | None,
    now: datetime | None = None,
) -> pd.DataFrame:
    """Build the pending latest-assessment queue in the default oldest-first order."""
    columns = [
        "patient_id",
        "assessment_id",
        "assessment_time",
        "outcome",
        "suggested_priority",
        "matched_rules",
        "missing_information_status",
        "review_status",
        "elapsed_time",
        "elapsed_seconds",
    ]
    clock = now or datetime.now()
    latest = latest_assessments(assessments)
    if latest.empty:
        return pd.DataFrame(columns=columns)
    pairs = valid_review_pairs(reviews)
    pending = latest[latest.apply(lambda row: assessment_is_pending(row, pairs), axis=1)].copy()
    if pending.empty:
        return pd.DataFrame(columns=columns)
    labels = pending["assessment_time"].map(lambda value: format_elapsed(value, clock))
    pending["elapsed_time"] = [label for label, _seconds in labels]
    pending["elapsed_seconds"] = [seconds for _label, seconds in labels]
    pending["matched_rules"] = pending["rule_ids"].map(_rule_label) if "rule_ids" in pending.columns else "none"
    pending["missing_information_status"] = pending["missing_information"].map(missing_information_status) if "missing_information" in pending.columns else MISSING_UNKNOWN
    pending["review_status"] = PENDING_STATUS
    pending["outcome"] = pending["outcome"].map(_text) if "outcome" in pending.columns else ""
    pending["suggested_priority"] = pending["suggested_priority"].map(_text) if "suggested_priority" in pending.columns else ""
    queue = pending[columns]
    return sort_review_queue(queue, DEFAULT_SORT)


def older_pending_assessments(
    assessments: pd.DataFrame | None,
    reviews: pd.DataFrame | None,
) -> pd.DataFrame:
    """Pending resolved assessments that are not the patient's actual latest assessment."""
    if assessments is None or assessments.empty:
        return pd.DataFrame() if assessments is None else assessments.iloc[0:0].copy()
    pairs = valid_review_pairs(reviews)
    normalized = resolve_assessments(assessments).resolved
    if normalized.empty:
        return normalized
    ordered = _with_order(normalized)
    pending = ordered[ordered.apply(lambda row: assessment_is_pending(row, pairs), axis=1)]
    if pending.empty:
        return pending.drop(columns=["_time", "_order"], errors="ignore")
    latest_ids = set(latest_assessments(assessments)["assessment_id"].map(_text))
    older = pending[~pending["assessment_id"].map(_text).isin(latest_ids)]
    return older.drop(columns=["_time", "_order"])


def sort_review_queue(queue: pd.DataFrame, order: str) -> pd.DataFrame:
    """Sort a queue. Missing timestamps and elapsed values stay at the end."""
    if queue.empty:
        return queue.copy()
    frame = queue.copy()
    frame["_time"] = pd.to_datetime(frame["assessment_time"], errors="coerce", format="mixed")
    frame["_id"] = frame["assessment_id"].map(_text)
    if order == SORT_NEWEST:
        frame = frame.sort_values(["_time", "_id"], ascending=[False, False], na_position="last", kind="mergesort")
    elif order == SORT_LONGEST_WAIT:
        frame = frame.sort_values(["elapsed_seconds", "_id"], ascending=[False, True], na_position="last", kind="mergesort")
    elif order == SORT_SHORTEST_WAIT:
        frame = frame.sort_values(["elapsed_seconds", "_id"], ascending=[True, True], na_position="last", kind="mergesort")
    else:
        frame = frame.sort_values(["_time", "_id"], ascending=[True, True], na_position="last", kind="mergesort")
    return frame.drop(columns=["_time", "_id"])


def apply_queue_filters(
    queue: pd.DataFrame,
    *,
    patient_query: str = "",
    assessment_query: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
    outcome: str = ALL_OUTCOMES,
    missing_status: str = ALL_MISSING,
    order: str = DEFAULT_SORT,
) -> pd.DataFrame:
    """Filter, then sort. An inverted date range matches no rows."""
    if queue.empty:
        return queue.copy()
    filtered = queue.copy()
    patient_query = patient_query.strip()
    assessment_query = assessment_query.strip()
    if patient_query:
        filtered = filtered[filtered["patient_id"].astype(str).str.contains(patient_query, case=False, na=False, regex=False)]
    if assessment_query:
        filtered = filtered[filtered["assessment_id"].astype(str).str.contains(assessment_query, case=False, na=False, regex=False)]
    if date_from is not None and date_to is not None and date_from > date_to:
        filtered = filtered.iloc[0:0]
    else:
        timestamps = pd.to_datetime(filtered["assessment_time"], errors="coerce")
        if date_from is not None:
            filtered = filtered[timestamps.dt.date.ge(date_from) & timestamps.notna()]
            timestamps = pd.to_datetime(filtered["assessment_time"], errors="coerce")
        if date_to is not None:
            filtered = filtered[timestamps.dt.date.le(date_to) & timestamps.notna()]
    if outcome and outcome != ALL_OUTCOMES:
        filtered = filtered[filtered["outcome"].astype(str).eq(outcome)]
    if missing_status and missing_status != ALL_MISSING:
        filtered = filtered[filtered["missing_information_status"].astype(str).eq(missing_status)]
    return sort_review_queue(filtered, order)


def queue_summary(queue: pd.DataFrame) -> dict[str, int]:
    """Count the supplied rows. Callers pass the filtered queue so cards match the table."""
    if queue.empty:
        return {"total": 0, "red": 0, "referral": 0, "insufficient": 0, "denominator": 0}
    outcomes = queue["outcome"].astype(str)
    return {
        "total": int(len(queue)),
        "red": int(outcomes.str.startswith("Red").sum()),
        "referral": int(outcomes.eq("Professional review required").sum()),
        "insufficient": int(outcomes.eq("Insufficient information").sum()),
        "denominator": int(len(queue)),
    }


def render_review_queue(
    assessments: pd.DataFrame,
    reviews: pd.DataFrame,
    open_assessment: Callable[[str, str], None],
    now: datetime | None = None,
) -> None:
    """Render the review queue from the supplied tables. Nothing is hardcoded."""
    st.caption(
        "This queue is an administrative review workflow for academic simulation. "
        "It is not a clinically validated patient scheduling or prioritisation system."
    )
    st.caption(ELIGIBILITY_SUMMARY)
    queue = build_review_queue(assessments, reviews, now)
    older = older_pending_assessments(assessments, reviews)
    for message in population_messages(resolve_assessments(assessments)):
        st.warning(message, icon=":material/warning:")
    st.caption(
        f"Older pending assessments kept in history and excluded from this queue: {len(older)}. "
        "This count is not changed by the filters below."
    )
    st.caption(DASHBOARD_DISTINCTION)

    patient_query, assessment_query, date_from, date_to, outcome, missing_status, order = _queue_controls(queue)
    date_from = _as_date(date_from)
    date_to = _as_date(date_to)
    if date_from is not None and date_to is not None and date_from > date_to:
        st.error("The assessment start date is after the end date. Choose a start date on or before the end date.", icon=":material/error:")
    shown = apply_queue_filters(
        queue,
        patient_query=patient_query,
        assessment_query=assessment_query,
        date_from=date_from,
        date_to=date_to,
        outcome=outcome,
        missing_status=missing_status,
        order=order,
    )
    summary = queue_summary(shown)
    with st.container(key="queue_kpis"):
        total, red, referral, insufficient = st.columns(4)
        total.metric("Pending latest assessments", f"{summary['total']:,}", border=True)
        red.metric("Pending red-criterion matches", f"{summary['red']:,}", border=True)
        referral.metric("Pending professional-review referrals", f"{summary['referral']:,}", border=True)
        insufficient.metric("Pending insufficient information", f"{summary['insufficient']:,}", border=True)
    st.caption(INDICATOR_SUMMARY)
    st.caption(f"Showing {summary['total']:,} of {len(queue):,} eligible latest assessments. Ordered by {order[0].lower() + order[1:]}.")

    if queue.empty:
        st.info("No latest assessments are awaiting professional review.", icon=":material/inbox:")
        return
    if shown.empty:
        st.info("No queue records match the selected search and filters.", icon=":material/search_off:")
        return

    display = shown.drop(columns=["elapsed_seconds"])
    st.dataframe(
        display,
        column_config={
            "patient_id": st.column_config.TextColumn("Patient ID"),
            "assessment_id": st.column_config.TextColumn("Assessment ID"),
            "assessment_time": st.column_config.TextColumn("Assessment date and time"),
            "outcome": st.column_config.TextColumn("System-generated outcome"),
            "suggested_priority": st.column_config.TextColumn("Suggested priority"),
            "matched_rules": st.column_config.TextColumn("Matched rule identifiers"),
            "missing_information_status": st.column_config.TextColumn("Missing information"),
            "review_status": st.column_config.TextColumn("Review status"),
            "elapsed_time": st.column_config.TextColumn("Elapsed time since assessment"),
        },
        hide_index=True,
        width="stretch",
        alt="Latest simulated assessments awaiting professional review",
    )
    labels = {
        _text(row["assessment_id"]): f"{_text(row['assessment_id'])} · {_text(row['patient_id'])}"
        for _, row in shown.iterrows()
    }
    if st.session_state.get("queue_selection") not in labels:
        st.session_state.pop("queue_selection", None)
    selected = st.selectbox(
        "Assessment to review",
        list(labels),
        format_func=lambda value: labels.get(value, value),
        key="queue_selection",
    )
    selected_row = shown[shown["assessment_id"].map(_text).eq(selected)]
    if selected_row.empty:
        st.error("The selected assessment is no longer in the filtered queue.", icon=":material/error:")
        return
    patient_id = _text(selected_row.iloc[0]["patient_id"])
    st.button(
        "Open for professional review",
        type="primary",
        icon=":material/rate_review:",
        on_click=open_assessment,
        args=(patient_id, selected),
        key="queue_open_button",
    )


def _as_date(value: object) -> date | None:
    if value is None or value == ():
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _queue_controls(queue: pd.DataFrame) -> tuple[str, str, date | None, date | None, str, str, str]:
    search_left, search_right = st.columns(2)
    with search_left:
        patient_query = st.text_input("Patient ID search", placeholder="e.g. MCGH-101", key="queue_patient_search")
    with search_right:
        assessment_query = st.text_input("Assessment ID search", placeholder="e.g. MCGH-A-101", key="queue_assessment_search")
    date_left, date_right = st.columns(2)
    with date_left:
        date_from = st.date_input("Assessment date from", value=None, key="queue_date_from")
    with date_right:
        date_to = st.date_input("Assessment date to", value=None, key="queue_date_to")
    outcomes = [ALL_OUTCOMES]
    if not queue.empty:
        outcomes.extend(sorted({value for value in queue["outcome"].map(_text).tolist() if value}))
    filter_left, filter_middle, filter_right = st.columns(3)
    with filter_left:
        outcome = st.selectbox("System-generated outcome", outcomes, key="queue_outcome")
    with filter_middle:
        missing_status = st.selectbox(
            "Missing information status",
            [ALL_MISSING, MISSING_RECORDED, MISSING_NONE, MISSING_UNKNOWN],
            key="queue_missing",
        )
    with filter_right:
        order = st.selectbox("Queue order", SORT_OPTIONS, key="queue_sort")
    return patient_query, assessment_query, date_from, date_to, outcome, missing_status, order
