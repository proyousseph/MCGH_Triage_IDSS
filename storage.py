"""Small, defensive CSV persistence helpers for simulated MCGH data."""

from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd


REGISTRATION_COLUMNS = [
    "patient_id",
    "age",
    "presenting_concern",
    "arrival_time",
    "review_status",
    "suggested_priority",
]

ASSESSMENT_COLUMNS = [
    "assessment_id",
    "patient_id",
    "assessment_time",
    "age",
    "unresponsive",
    "stridor",
    "heavy_bleeding",
    "heart_rate",
    "clinical_concern",
    "outcome",
    "suggested_priority",
    "rule_ids",
    "explanation",
    "missing_information",
    "source_section",
    "source_url",
    "knowledge_base_version",
    "professional_review_required",
    "record_status",
]

REVIEW_COLUMNS = [
    "review_id",
    "assessment_id",
    "patient_id",
    "review_time",
    "reviewer_id",
    "review_action",
    "original_outcome",
    "original_priority",
    "final_priority",
    "review_comment",
]

PROFESSIONAL_COLUMNS = [
    "professional_id",
    "full_name",
    "role",
    "department",
    "registration_time",
    "status",
]


class StorageError(Exception):
    """A simulated CSV could not be read, so it must not be replaced."""


def _text(value: object, fallback: str = "") -> str:
    if value is None:
        return fallback
    try:
        if pd.isna(value):
            return fallback
    except TypeError:
        pass
    text = str(value).strip()
    return fallback if text.lower() == "nan" else text


def _read_csv(path: Path) -> pd.DataFrame:
    """Read an existing CSV or raise StorageError without changing the file."""
    try:
        return pd.read_csv(path)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, OSError, UnicodeDecodeError) as error:
        raise StorageError(f"Could not read {path.name}. The file was not replaced.") from error


def load_table(path: Path, columns: list[str]) -> pd.DataFrame:
    """Read a CSV and return exactly the requested columns in a safe order."""
    if not path.exists():
        return pd.DataFrame(columns=columns)
    frame = _read_csv(path)
    for column in columns:
        if column not in frame.columns:
            frame[column] = ""
    return frame[columns]


def save_table(frame: pd.DataFrame, path: Path, columns: list[str]) -> None:
    """Atomically replace one readable simulated-data CSV without touching backups."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        _read_csv(path)
    output = frame.reindex(columns=columns).copy()
    with NamedTemporaryFile("w", encoding="utf-8", newline="", delete=False, dir=path.parent, suffix=".tmp") as handle:
        temporary = Path(handle.name)
        output.to_csv(handle, index=False)
    temporary.replace(path)


def project_registration_summary(
    patients: pd.DataFrame,
    assessments: pd.DataFrame,
    reviews: pd.DataFrame,
) -> pd.DataFrame:
    """Set each registration from its latest assessment, not from an older review."""
    if patients.empty or assessments.empty:
        return patients
    patients = patients.copy()
    assessed = assessments.copy()
    assessed["_time"] = pd.to_datetime(assessed["assessment_time"], errors="coerce")
    assessed["_order"] = range(len(assessed))
    assessed = assessed.sort_values(["_time", "_order"], na_position="first", kind="mergesort")
    latest = assessed.drop_duplicates("patient_id", keep="last")
    reviewed_ids = set()
    if not reviews.empty and "assessment_id" in reviews.columns:
        reviewed_ids = {_text(value) for value in reviews["assessment_id"].tolist()}
    for _, row in latest.iterrows():
        patient_id = _text(row.get("patient_id"))
        if not patient_id:
            continue
        mask = patients["patient_id"].astype(str).str.strip().eq(patient_id)
        if not mask.any():
            continue
        status = "Reviewed" if _text(row.get("assessment_id")) in reviewed_ids else "Awaiting review"
        priority = _text(row.get("suggested_priority"), "Not assessed") or "Not assessed"
        patients.loc[mask, "review_status"] = status
        patients.loc[mask, "suggested_priority"] = priority
    return patients


def project_assessment_review_status(assessments: pd.DataFrame, reviews: pd.DataFrame) -> pd.DataFrame:
    """Mark an assessment reviewed only when a review points at that assessment id."""
    if assessments.empty or reviews.empty or "assessment_id" not in reviews.columns:
        return assessments
    reviewed_ids = {_text(value) for value in reviews["assessment_id"].tolist()}
    assessments = assessments.copy()
    mask = assessments["assessment_id"].astype(str).str.strip().isin(reviewed_ids)
    assessments.loc[mask, "record_status"] = "Reviewed"
    return assessments


def validate_review_target(record: dict[str, object], patients: pd.DataFrame, assessments: pd.DataFrame) -> None:
    """Reject a review that is not linked to a saved assessment for the same patient."""
    assessment_id = _text(record.get("assessment_id"))
    patient_id = _text(record.get("patient_id"))
    if not assessment_id or not patient_id:
        raise StorageError("This review was not saved because the assessment id and patient id are required.")
    if assessments.empty or "assessment_id" not in assessments.columns:
        raise StorageError(f"This review was not saved because assessment {assessment_id} is not in the assessment history.")
    matches = assessments[assessments["assessment_id"].astype(str).str.strip().eq(assessment_id)]
    if matches.empty:
        raise StorageError(f"This review was not saved because assessment {assessment_id} is not in the assessment history.")
    if _text(matches.iloc[0].get("patient_id")) != patient_id:
        raise StorageError("This review was not saved because the patient id does not match that assessment.")
    if patients.empty or not patients["patient_id"].astype(str).str.strip().eq(patient_id).any():
        raise StorageError(f"This review was not saved because patient {patient_id} is not registered.")


def next_id(frame: pd.DataFrame, column: str, prefix: str) -> str:
    if frame.empty:
        return f"{prefix}-001"
    values = frame[column].astype(str).str.extract(rf"{prefix}-(\d+)")[0]
    numbers = pd.to_numeric(values, errors="coerce")
    next_number = int(numbers.max()) + 1 if numbers.notna().any() else 1
    return f"{prefix}-{next_number:03d}"
