"""Shared assessment resolution and information-completeness rules.

These helpers do not rewrite CSV files. Duplicate and ambiguous rows stay in
storage and are reported by the callers.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import pandas as pd


COMPLETE = "complete"
MISSING = "missing"
NOT_ASSESSABLE = "not assessable"
LABEL_COMPLETE = "Complete applicable observations"
LABEL_MISSING = "Applicable observations missing"
LABEL_NOT_ASSESSABLE = "Completeness cannot be assessed"
_COMPARISON_FIELDS = ("assessment_time", "outcome", "suggested_priority", "rule_ids", "missing_information")


def text(value: object) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except TypeError:
        pass
    rendered = str(value).strip()
    return "" if rendered.lower() == "nan" else rendered


def parse_list(value: object) -> tuple[str, ...] | None:
    """Return a saved string list. Blank and malformed values are not a list."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    rendered = str(value).strip()
    if not rendered or rendered.lower() == "nan":
        return None
    try:
        parsed = json.loads(rendered)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, list):
        return None
    return tuple(item for item in (text(entry) for entry in parsed) if item)


def classify_missing_information(value: object) -> str:
    """Classify the saved missing-information value.

    A valid empty list means the applicable observations are complete.
    A non-empty list means one or more applicable observations are missing.
    A blank or malformed value cannot be assessed. Observations that are
    outside the assessment scope are not added by this function.
    """
    parsed = parse_list(value)
    if parsed is None:
        return NOT_ASSESSABLE
    if parsed:
        return MISSING
    return COMPLETE


def missing_information_label(value: object) -> str:
    return {
        COMPLETE: LABEL_COMPLETE,
        MISSING: LABEL_MISSING,
        NOT_ASSESSABLE: LABEL_NOT_ASSESSABLE,
    }[classify_missing_information(value)]


def outside_adult_scope(row: pd.Series) -> bool:
    """Return whether adult red-criterion signs are outside this assessment."""
    source = text(row.get("source_section")).lower()
    if "chart scope" in source or "outside" in source:
        return True
    age_text = text(row.get("age"))
    if not age_text:
        return False
    try:
        age = float(age_text)
    except ValueError:
        return False
    return age < 12


def _signature(row: pd.Series) -> tuple[object, ...]:
    parts: list[object] = [text(row.get("patient_id"))]
    for field in _COMPARISON_FIELDS:
        value = row.get(field, "")
        if field in ("rule_ids", "missing_information"):
            parsed = parse_list(value)
            parts.append(("list", parsed) if parsed is not None else ("raw", text(value)))
        else:
            parts.append(text(value))
    return tuple(parts)


@dataclass(frozen=True)
class AssessmentResolution:
    """Resolved rows plus the counts excluded from that population."""

    resolved: pd.DataFrame
    raw_count: int
    missing_identifier_count: int
    identical_extra_count: int
    ambiguous_row_count: int
    ambiguous_ids: tuple[str, ...]

    @property
    def excluded_population_count(self) -> int:
        return self.missing_identifier_count + self.identical_extra_count + self.ambiguous_row_count


def resolve_assessments(assessments: pd.DataFrame | None) -> AssessmentResolution:
    """Keep one unambiguous row per assessment ID.

    Identical copies keep the first file-order row. An assessment ID linked to
    more than one patient, or to conflicting saved values, is excluded entirely.
    The input frame is not changed.
    """
    if assessments is None or assessments.empty:
        empty = pd.DataFrame() if assessments is None else assessments.iloc[0:0].copy()
        return AssessmentResolution(empty, 0, 0, 0, 0, ())
    frame = assessments.copy()
    frame["_order"] = range(len(frame))
    frame["_patient"] = frame["patient_id"].map(text) if "patient_id" in frame.columns else ""
    frame["_assessment"] = frame["assessment_id"].map(text) if "assessment_id" in frame.columns else ""
    missing_mask = frame["_patient"].eq("") | frame["_assessment"].eq("")
    usable = frame.loc[~missing_mask].sort_values("_order", kind="mergesort")
    kept: list[pd.DataFrame] = []
    ambiguous_ids: list[str] = []
    ambiguous_rows = 0
    identical_extra = 0
    for assessment_id, group in usable.groupby("_assessment", sort=False):
        ordered = group.sort_values("_order", kind="mergesort")
        signatures = {_signature(row) for _, row in ordered.iterrows()}
        if len(signatures) > 1:
            ambiguous_ids.append(str(assessment_id))
            ambiguous_rows += int(len(ordered))
            continue
        kept.append(ordered.iloc[[0]])
        identical_extra += int(len(ordered) - 1)
    resolved = pd.concat(kept, ignore_index=True) if kept else frame.iloc[0:0].copy()
    if not resolved.empty:
        resolved["patient_id"] = resolved["_patient"]
        resolved["assessment_id"] = resolved["_assessment"]
        resolved = resolved.drop(columns=["_patient", "_assessment"])
    return AssessmentResolution(
        resolved,
        int(len(frame)),
        int(missing_mask.sum()),
        identical_extra,
        ambiguous_rows,
        tuple(ambiguous_ids),
    )


def latest_assessments(assessments: pd.DataFrame | None) -> pd.DataFrame:
    """Return each patient's actual latest resolved assessment.

    The latest timestamp wins. Equal timestamps keep the later file order.
    Ambiguous assessment IDs are already excluded, so a filter cannot turn an
    older row into the current assessment.
    """
    resolved = resolve_assessments(assessments).resolved
    if resolved.empty or "patient_id" not in resolved.columns:
        return resolved
    ordered = resolved.copy()
    ordered["_time"] = pd.to_datetime(ordered["assessment_time"], errors="coerce", format="mixed") if "assessment_time" in ordered.columns else pd.NaT
    ordered["_order"] = ordered["_order"] if "_order" in ordered.columns else range(len(ordered))
    ordered = ordered.sort_values(["_time", "_order"], na_position="first", kind="mergesort")
    latest = ordered.drop_duplicates("patient_id", keep="last")
    return latest.drop(columns=["_time", "_order"], errors="ignore").reset_index(drop=True)


def population_messages(resolution: AssessmentResolution) -> list[str]:
    """Describe rows left out of the resolved population. Files are not changed."""
    messages: list[str] = []
    if resolution.missing_identifier_count:
        count = resolution.missing_identifier_count
        noun = "assessment row is" if count == 1 else "assessment rows are"
        messages.append(f"{count} {noun} missing a patient ID or an assessment ID. They remain in the CSV and are excluded from assessment indicators.")
    if resolution.identical_extra_count:
        count = resolution.identical_extra_count
        copied = "additional assessment row copies" if count == 1 else "additional assessment rows copy"
        messages.append(f"{count} {copied} an earlier row. Rows that repeat an assessment ID with the same patient and the same saved result keep the first row. The CSV was not changed.")
    if resolution.ambiguous_row_count:
        identifiers = ", ".join(resolution.ambiguous_ids)
        count = resolution.ambiguous_row_count
        noun = "assessment row uses" if count == 1 else "assessment rows use"
        messages.append(
            f"{count} {noun} an ambiguous assessment ID ({identifiers}). "
            "The same ID refers to more than one patient or to conflicting saved values. "
            "Those rows are excluded from the Review Queue, analytics, and the current-assessment display. The CSV was not changed."
        )
    return messages


def patient_timeline(patient_id: str, assessments: pd.DataFrame | None, reviews: pd.DataFrame | None) -> pd.DataFrame:
    """Chronological assessments and the reviews attached to those assessments."""
    columns = ["time", "record", "assessment_id", "detail", "priority", "status", "review_action", "comment"]
    patient_key = text(patient_id)
    resolution = resolve_assessments(assessments)
    if resolution.resolved.empty or not patient_key:
        return pd.DataFrame(columns=columns)
    rows = resolution.resolved[resolution.resolved["patient_id"].map(text).eq(patient_key)].copy()
    if rows.empty:
        return pd.DataFrame(columns=columns)
    current_id = ""
    latest = latest_assessments(assessments)
    if not latest.empty:
        matched = latest[latest["patient_id"].map(text).eq(patient_key)]
        if not matched.empty:
            current_id = text(matched.iloc[0].get("assessment_id"))
    events: list[dict[str, str]] = []
    for _, row in rows.iterrows():
        assessment_id = text(row.get("assessment_id"))
        events.append({
            "time": text(row.get("assessment_time")),
            "record": "Assessment",
            "assessment_id": assessment_id,
            "detail": text(row.get("outcome")),
            "priority": text(row.get("suggested_priority")),
            "status": "Current assessment" if assessment_id == current_id else "Earlier assessment",
            "review_action": "",
            "comment": "",
            "_order": int(row["_order"]) if "_order" in row.index and text(row.get("_order")) else 0,
        })
    review_frame = reviews.copy() if reviews is not None and not reviews.empty else pd.DataFrame()
    if not review_frame.empty and {"assessment_id", "patient_id"}.issubset(review_frame.columns):
        assessment_ids = set(rows["assessment_id"].map(text))
        for order, (_, review) in enumerate(review_frame.iterrows()):
            assessment_id = text(review.get("assessment_id"))
            if text(review.get("patient_id")) != patient_key or assessment_id not in assessment_ids:
                continue
            events.append({
                "time": text(review.get("review_time")),
                "record": "Professional review",
                "assessment_id": assessment_id,
                "detail": text(review.get("final_priority")),
                "priority": text(review.get("final_priority")),
                "status": f"Decision for {assessment_id}",
                "review_action": text(review.get("review_action")),
                "comment": text(review.get("review_comment")),
                "_order": 100000 + order,
            })
    timeline = pd.DataFrame(events)
    timeline["_time"] = pd.to_datetime(timeline["time"], errors="coerce", format="mixed")
    timeline = timeline.sort_values(["_time", "_order"], na_position="last", kind="mergesort")
    return timeline.drop(columns=["_time", "_order"]).reset_index(drop=True)
