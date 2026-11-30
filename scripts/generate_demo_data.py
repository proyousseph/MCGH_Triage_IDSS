"""Reproducible synthetic demonstration data for the MCGH triage prototype.

The generator builds simulated observations, passes every assessment through
the existing inference engine, and writes a separate CSV directory. It does
not change clinical rules, and it refuses to write the original data folder.

These records are simulated demonstration cases. They are not hospital
statistics, clinical validation, or a reference standard.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from inference_engine import Assessment, evaluate
from knowledge_base import IITT_URL, KNOWLEDGE_BASE_VERSION
from storage import (
    ASSESSMENT_COLUMNS,
    PROFESSIONAL_COLUMNS,
    REGISTRATION_COLUMNS,
    REVIEW_COLUMNS,
    project_assessment_review_status,
    project_registration_summary,
    save_table,
)

SEED = 6401
REFERENCE_DATE = date(2026, 11, 29)
LIVE_DATA_DIR = ROOT / "data"
DEFAULT_OUTPUT = LIVE_DATA_DIR / "demo_expanded"

RED = "Red criterion matched (simulation)"
REFERRAL = "Professional review required"
INSUFFICIENT = "Insufficient information"
HIGH = "High acuity resuscitation area (simulation)"
NONE = "No supported recommendation"
ACCEPT = "Accept system suggestion"
OVERRIDE = "Override suggestion"

TARGETS = {
    "patients": 100,
    "assessed_patients": 90,
    "unassessed_patients": 10,
    "assessments": 120,
    "reviewed": 90,
    "pending": 30,
    "latest_pending": 25,
    "older_pending": 5,
    "professionals": 5,
    "reviews": 100,
    "red": 40,
    "referral": 60,
    "insufficient": 20,
    "repeated_patients": 30,
    "latest_accept": 65,
    "latest_override": 25,
    "record_acceptances": 70,
    "record_overrides": 30,
    "multiple_rule_matches": 6,
}

PROFESSIONALS = (
    ("MCGH-P-001", "Hodan Ali (simulation)", "Simulated triage nurse", "Emergency Department"),
    ("MCGH-P-002", "Amina Farah (simulation)", "Simulated medical officer", "Emergency Department"),
    ("MCGH-P-003", "Abdi Noor (simulation)", "Simulated clinical officer", "Emergency Department"),
    ("MCGH-P-004", "Fartun Hassan (simulation)", "Simulated senior nurse", "Observation area"),
    ("MCGH-P-005", "Sahra Mohamed (simulation)", "Simulated nurse educator", "Training and simulation"),
)

CONCERNS = {
    "R01": "Simulated unresponsiveness",
    "R02": "Simulated noisy breathing",
    "R03": "Simulated heavy bleeding",
    "R04_LOW": "Simulated slow heart rate",
    "R04_HIGH": "Simulated fast heart rate",
    "R04_EDGE_LOW": "Simulated heart rate below the documented red threshold",
    "R04_EDGE_HIGH": "Simulated heart rate above the documented red threshold",
    "MULTI_R01_R02": "Simulated unresponsiveness with noisy breathing",
    "MULTI_R01_R03": "Simulated unresponsiveness with heavy bleeding",
    "MULTI_R02_R03": "Simulated noisy breathing with heavy bleeding",
    "MULTI_R01_R04": "Simulated unresponsiveness with a fast heart rate",
    "MULTI_R03_R04": "Simulated heavy bleeding with a slow heart rate",
    "MULTI_R01_R02_R03": "Simulated unresponsiveness, noisy breathing, and heavy bleeding",
    "RED_MISSING": "Simulated unresponsiveness with an unrecorded heart rate",
    "CONCERN": "Simulated clinical concern without a supported red sign",
    "CONCERN_MISSING": "Simulated clinical concern with an unrecorded heart rate",
    "NO_MATCH": "Simulated completed checks without a supported red sign",
    "BOUNDARY_50": "Simulated heart rate at the 50 bpm boundary",
    "BOUNDARY_150": "Simulated heart rate at the 150 bpm boundary",
    "UNDER12": "Simulated presentation outside the adult chart age range",
    "MISS_HR": "Simulated assessment with an unrecorded heart rate",
    "MISS_R01": "Simulated assessment with unresponsiveness not recorded",
    "MISS_R02": "Simulated assessment with stridor not recorded",
    "MISS_R03": "Simulated assessment with bleeding status not recorded",
    "MISS_MULTI": "Simulated assessment with more than one sign not recorded",
    "MISS_CONCERN": "Simulated assessment with clinical concern not recorded",
}

FAMILY = {}
for _code in (
    "R01", "R02", "R03", "R04_LOW", "R04_HIGH", "R04_EDGE_LOW", "R04_EDGE_HIGH",
    "MULTI_R01_R02", "MULTI_R01_R03", "MULTI_R02_R03", "MULTI_R01_R04", "MULTI_R03_R04", "MULTI_R01_R02_R03",
    "RED_MISSING",
):
    FAMILY[_code] = RED
for _code in ("CONCERN", "CONCERN_MISSING", "NO_MATCH", "BOUNDARY_50", "BOUNDARY_150", "UNDER12"):
    FAMILY[_code] = REFERRAL
for _code in ("MISS_HR", "MISS_R01", "MISS_R02", "MISS_R03", "MISS_MULTI", "MISS_CONCERN"):
    FAMILY[_code] = INSUFFICIENT

ACCEPT_COMMENT = "Simulated workflow: the demonstration reviewer accepted the system suggestion. This is not a clinical validation."
OVERRIDE_COMMENT = "Simulated workflow: the demonstration reviewer recorded a different priority for training. This is not a clinical justification or a reference standard."
LATER_COMMENT = "Simulated workflow: a later demonstration review was recorded for the same assessment. The original system suggestion was not changed."
UNDER12_AGES = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 8)


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    reference: date


def window_for(reference: date) -> Window:
    """Return the 30-day demonstration window ending at 18:00 on `reference`."""
    end = datetime.combine(reference, time(18, 0, 0))
    start = datetime.combine(reference - timedelta(days=29), time(8, 0, 0))
    return Window(start, end, reference)


@dataclass
class Item:
    code: str
    disposition: str
    review_plan: str = ""
    demos: tuple[str, ...] = ()
    patient_index: int = -1
    sequence: int = 1


@dataclass
class PatientBuild:
    age: int
    concern: str
    assessments: list[Item] = field(default_factory=list)
    unassessed: bool = False


def _copies(code: str, count: int, disposition: str) -> list[Item]:
    plan = "none" if disposition != "reviewed" else ""
    return [Item(code, disposition, plan) for _ in range(count)]


def _catalogue() -> tuple[list[Item], list[Item], list[Item]]:
    latest = (
        _copies("R01", 2, "latest_pending")
        + _copies("R02", 2, "latest_pending")
        + _copies("R03", 1, "latest_pending")
        + _copies("R04_HIGH", 1, "latest_pending")
        + _copies("MULTI_R01_R02", 1, "latest_pending")
        + _copies("RED_MISSING", 1, "latest_pending")
        + _copies("CONCERN", 4, "latest_pending")
        + _copies("CONCERN_MISSING", 2, "latest_pending")
        + _copies("NO_MATCH", 2, "latest_pending")
        + _copies("UNDER12", 1, "latest_pending")
        + _copies("BOUNDARY_50", 1, "latest_pending")
        + _copies("MISS_HR", 2, "latest_pending")
        + _copies("MISS_R01", 1, "latest_pending")
        + _copies("MISS_R02", 1, "latest_pending")
        + _copies("MISS_R03", 1, "latest_pending")
        + _copies("MISS_MULTI", 1, "latest_pending")
        + _copies("MISS_CONCERN", 1, "latest_pending")
    )
    older = [
        Item("R01", "older_pending", "none"),
        Item("R04_LOW", "older_pending", "none"),
        Item("CONCERN", "older_pending", "none"),
        Item("NO_MATCH", "older_pending", "none"),
        Item("MISS_HR", "older_pending", "none"),
    ]
    reviewed = (
        _copies("R01", 5, "reviewed")
        + _copies("R02", 6, "reviewed")
        + _copies("R03", 6, "reviewed")
        + _copies("R04_LOW", 2, "reviewed")
        + _copies("R04_HIGH", 2, "reviewed")
        + _copies("R04_EDGE_LOW", 1, "reviewed")
        + _copies("R04_EDGE_HIGH", 1, "reviewed")
        + [Item(code, "reviewed") for code in ("MULTI_R02_R03", "MULTI_R01_R03", "MULTI_R01_R04", "MULTI_R03_R04", "MULTI_R01_R02_R03")]
        + _copies("RED_MISSING", 2, "reviewed")
        + _copies("CONCERN", 13, "reviewed")
        + _copies("CONCERN_MISSING", 8, "reviewed")
        + _copies("NO_MATCH", 13, "reviewed")
        + _copies("BOUNDARY_50", 1, "reviewed")
        + _copies("BOUNDARY_150", 2, "reviewed")
        + _copies("UNDER12", 11, "reviewed")
        + _copies("MISS_HR", 3, "reviewed")
        + _copies("MISS_R01", 2, "reviewed")
        + _copies("MISS_R02", 2, "reviewed")
        + _copies("MISS_R03", 2, "reviewed")
        + _copies("MISS_MULTI", 2, "reviewed")
        + _copies("MISS_CONCERN", 1, "reviewed")
    )
    if len(latest) != 25 or len(older) != 5 or len(reviewed) != 90:
        raise RuntimeError(f"Catalogue size mismatch: {len(latest)}, {len(older)}, {len(reviewed)}")
    return latest, older, reviewed


def _claim(pool: list[Item], code: str, plan: str, demos: tuple[str, ...]) -> Item:
    for item in pool:
        if item.code == code and item.review_plan in {"", "none"}:
            item.review_plan = plan
            item.demos = demos
            pool.remove(item)
            return item
    raise RuntimeError(f"No unused {code} item is available to claim.")


def _patient(item: Item, age: int) -> PatientBuild:
    item.sequence = 1
    return PatientBuild(age=age, concern=CONCERNS[item.code], assessments=[item])


def _pair(first: Item, second: Item, age: int, concern: str) -> PatientBuild:
    first.sequence = 1
    second.sequence = 2
    return PatientBuild(age=age, concern=concern, assessments=[first, second])


def _assign_remaining_plans(reviewed: list[Item]) -> None:
    needed = {"accept": 60, "override": 20, "accept_then_override": 5, "override_then_accept": 5}
    for item in reviewed:
        if item.review_plan:
            needed[item.review_plan] -= 1
    if any(count < 0 for count in needed.values()):
        raise RuntimeError(f"Pinned review plans exceed the target mix: {needed}")
    queue: list[str] = []
    for plan, count in needed.items():
        queue.extend([plan] * count)
    empty = [item for item in reviewed if not item.review_plan]
    if len(empty) != len(queue):
        raise RuntimeError(f"Review-plan assignment does not cover the reviewed assessments ({len(empty)} vs {len(queue)}).")
    for item, plan in zip(empty, queue):
        item.review_plan = plan


def _assemble_patients() -> list[PatientBuild]:
    latest, older, reviewed = _catalogue()
    named: list[PatientBuild] = []
    adult_age = 24

    def next_adult() -> int:
        nonlocal adult_age
        adult_age += 1
        if adult_age > 70:
            adult_age = 24
        return adult_age

    named.append(_patient(_claim(reviewed, "R01", "accept", ("S1", "S2", "S7")), next_adult()))
    named.append(_patient(_claim(reviewed, "MULTI_R01_R03", "accept", ("S3",)), next_adult()))
    named.append(_patient(_claim(reviewed, "MISS_HR", "accept", ("S4",)), next_adult()))
    named.append(_patient(_claim(reviewed, "CONCERN", "accept", ("S5",)), next_adult()))
    named.append(_patient(_claim(reviewed, "R02", "override", ("S8",)), next_adult()))
    named.append(_patient(_claim(latest, "R01", "none", ("S6",)), next_adult()))
    named.append(_pair(
        _claim(reviewed, "R04_HIGH", "accept", ("S9",)),
        _claim(latest, "R04_HIGH", "none", ("S9",)),
        next_adult(),
        "Simulated reassessment after an earlier professional review",
    ))
    named.append(_pair(
        _claim(reviewed, "R03", "accept_then_override", ("S10",)),
        _claim(reviewed, "NO_MATCH", "accept", ("S10",)),
        next_adult(),
        "Simulated history with two assessments and more than one review",
    ))

    pairs: list[PatientBuild] = []
    for _ in range(2):
        pairs.append(_pair(older.pop(0), latest.pop(0), next_adult(), "Simulated older pending assessment followed by a newer pending assessment"))
    for _ in range(3):
        pairs.append(_pair(older.pop(0), reviewed.pop(0), next_adult(), "Simulated older pending assessment followed by a newer reviewed assessment"))
    for _ in range(3):
        pairs.append(_pair(reviewed.pop(0), latest.pop(0), next_adult(), "Simulated reviewed assessment followed by a newer pending assessment"))
    for _ in range(20):
        pairs.append(_pair(reviewed.pop(0), reviewed.pop(0), next_adult(), "Simulated patient with two reviewed assessments"))

    singles: list[PatientBuild] = []
    under_index = 0
    for item in latest + reviewed:
        if item.code == "UNDER12":
            age = UNDER12_AGES[under_index]
            under_index += 1
        else:
            age = next_adult()
        singles.append(_patient(item, age))

    patients = named + pairs + singles
    patients.extend(PatientBuild(age=30 + index, concern="Simulated registration with no assessment yet", unassessed=True) for index in range(10))
    _assign_remaining_plans([item for patient in patients for item in patient.assessments if item.disposition == "reviewed"])
    _check_structure(patients)
    return patients


def _check_structure(patients: list[PatientBuild]) -> None:
    assessed = [patient for patient in patients if patient.assessments]
    items = [item for patient in assessed for item in patient.assessments]
    if len(patients) != 100 or len(assessed) != 90 or len(items) != 120:
        raise RuntimeError(f"Patient structure mismatch: {len(patients)} patients, {len(assessed)} assessed, {len(items)} assessments.")
    repeated = sum(len(patient.assessments) == 2 for patient in assessed)
    if repeated != 30:
        raise RuntimeError(f"Expected 30 patients with two assessments, found {repeated}.")
    dispositions = Counter(item.disposition for item in items)
    if dispositions["latest_pending"] != 25 or dispositions["older_pending"] != 5 or dispositions["reviewed"] != 90:
        raise RuntimeError(f"Disposition mismatch: {dispositions}")
    families = Counter(FAMILY[item.code] for item in items)
    if families[RED] != 40 or families[REFERRAL] != 60 or families[INSUFFICIENT] != 20:
        raise RuntimeError(f"Planned outcome family mismatch: {families}")
    plans = Counter(item.review_plan for item in items if item.disposition == "reviewed")
    if plans != {"accept": 60, "override": 20, "accept_then_override": 5, "override_then_accept": 5}:
        raise RuntimeError(f"Review-plan mismatch: {plans}")
    for patient in assessed:
        if any(item.code == "UNDER12" for item in patient.assessments) and any(item.code != "UNDER12" for item in patient.assessments):
            raise RuntimeError("An under-12 scenario was paired with an adult scenario.")
        if patient.age < 12 and any(item.code != "UNDER12" for item in patient.assessments):
            raise RuntimeError("A child age was assigned to an adult scenario.")
        if patient.age >= 12 and any(item.code == "UNDER12" for item in patient.assessments):
            raise RuntimeError("An adult age was assigned to an under-12 scenario.")


def _normal_hr(index: int) -> int:
    return 64 + (index % 9) * 4


def _observations(item: Item, age: int, index: int) -> tuple[int, dict[str, bool | None], int | None, bool | None]:
    signs: dict[str, bool | None] = {"R01": False, "R02": False, "R03": False}
    heart_rate: int | None = _normal_hr(index)
    concern: bool | None = False
    code = item.code
    if code == "R01":
        signs["R01"] = True
    elif code == "R02":
        signs["R02"] = True
    elif code == "R03":
        signs["R03"] = True
    elif code == "R04_LOW":
        heart_rate = (42, 45, 48)[index % 3]
    elif code == "R04_HIGH":
        heart_rate = (160, 168, 176)[index % 3]
    elif code == "R04_EDGE_LOW":
        heart_rate = 49
    elif code == "R04_EDGE_HIGH":
        heart_rate = 151
    elif code == "MULTI_R01_R02":
        signs["R01"] = True
        signs["R02"] = True
    elif code == "MULTI_R01_R03":
        signs["R01"] = True
        signs["R03"] = True
    elif code == "MULTI_R02_R03":
        signs["R02"] = True
        signs["R03"] = True
    elif code == "MULTI_R01_R04":
        signs["R01"] = True
        heart_rate = 170
    elif code == "MULTI_R03_R04":
        signs["R03"] = True
        heart_rate = 40
    elif code == "MULTI_R01_R02_R03":
        signs["R01"] = True
        signs["R02"] = True
        signs["R03"] = True
    elif code == "RED_MISSING":
        signs["R01"] = True
        heart_rate = None
    elif code == "CONCERN":
        concern = True
    elif code == "CONCERN_MISSING":
        concern = True
        heart_rate = None
    elif code == "BOUNDARY_50":
        heart_rate = 50
    elif code == "BOUNDARY_150":
        heart_rate = 150
    elif code == "MISS_HR":
        heart_rate = None
    elif code == "MISS_R01":
        signs["R01"] = None
    elif code == "MISS_R02":
        signs["R02"] = None
    elif code == "MISS_R03":
        signs["R03"] = None
    elif code == "MISS_MULTI":
        signs["R01"] = None
        signs["R02"] = None
    elif code == "MISS_CONCERN":
        concern = None
    elif code not in {"NO_MATCH", "UNDER12"}:
        raise RuntimeError(f"Unknown scenario code {code}")
    return age, signs, heart_rate, concern


def _label(value: bool | None) -> str:
    return {True: "Yes", False: "No", None: "Unknown / not assessed"}[value]


def _stamp(window: Window, day_offset: int, hour: int, minute: int) -> datetime:
    moment = datetime.combine(window.start.date() + timedelta(days=day_offset), time(hour, minute, 0))
    if moment < window.start or moment > window.end:
        raise RuntimeError(f"Timestamp {moment} is outside the simulation window.")
    return moment


def _unique(moment: datetime, used: set[datetime], latest_allowed: datetime) -> datetime:
    candidate = moment
    while candidate in used:
        candidate += timedelta(minutes=1)
        if candidate > latest_allowed:
            raise RuntimeError("Could not place a unique timestamp inside the simulation window.")
    used.add(candidate)
    return candidate


def _review_gap(index: int, start: datetime, latest_allowed: datetime) -> datetime:
    minutes = (25, 50, 120, 300, 720, 1440, 2880, 5760, 10080, 11520)[index % 10]
    candidate = start + timedelta(minutes=minutes)
    if candidate > latest_allowed:
        candidate = start + timedelta(minutes=25)
    if candidate > latest_allowed or candidate <= start:
        raise RuntimeError("A professional review could not be placed after its assessment.")
    return candidate


def _assign_times(patients: list[PatientBuild], window: Window) -> None:
    used: set[datetime] = set()
    for index, patient in enumerate(patients):
        day = min(29, round(index * 29 / 99))
        if len(patient.assessments) == 2 and day > 28:
            day = 28
        hour = 8 + (index % 8)
        minute = (index * 3) % 40
        patient.arrival = _unique(_stamp(window, day, hour, minute), used, window.end)
        first = _unique(patient.arrival + timedelta(minutes=30), used, window.end)
        assessment_times = [first]
        if len(patient.assessments) == 2:
            second = patient.arrival + timedelta(days=1)
            if second > window.end - timedelta(hours=2):
                second = first + timedelta(hours=3)
            assessment_times.append(_unique(second, used, window.end))
        previous_end = patient.arrival
        for sequence, item in enumerate(patient.assessments):
            item.assessment_time = assessment_times[sequence]
            if item.assessment_time <= previous_end:
                raise RuntimeError("Assessment times are not chronological.")
            review_limit = assessment_times[1] - timedelta(minutes=20) if sequence == 0 and len(assessment_times) == 2 else window.end
            item.review_times = []
            if item.review_plan == "none":
                previous_end = item.assessment_time
                continue
            steps = 2 if item.review_plan in {"accept_then_override", "override_then_accept"} else 1
            cursor = item.assessment_time
            for step in range(steps):
                if step == 0:
                    cursor = _review_gap(index + sequence, cursor, review_limit)
                else:
                    cursor = cursor + timedelta(minutes=45)
                    if cursor > review_limit:
                        cursor = item.review_times[0] + timedelta(minutes=15)
                    if cursor > review_limit or cursor <= item.review_times[0]:
                        raise RuntimeError("A repeated review could not be ordered before the next assessment.")
                cursor = _unique(cursor, used, review_limit)
                item.review_times.append(cursor)
            previous_end = item.review_times[-1]


def _override_priority(suggestion: str) -> str:
    if suggestion == HIGH:
        return REFERRAL
    if suggestion == REFERRAL:
        return NONE
    return REFERRAL


def _actions(plan: str) -> tuple[str, ...]:
    if plan == "accept":
        return (ACCEPT,)
    if plan == "override":
        return (OVERRIDE,)
    if plan == "accept_then_override":
        return (ACCEPT, OVERRIDE)
    if plan == "override_then_accept":
        return (OVERRIDE, ACCEPT)
    return ()


def _materialise(patients: list[PatientBuild], seed: int, window: Window) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rng = random.Random(seed)
    reviewer_ids = [PROFESSIONALS[rng.randrange(len(PROFESSIONALS))][0] for _ in range(TARGETS["reviews"] + 5)]
    reviewer_cursor = 0
    patient_rows = []
    assessment_rows = []
    review_rows = []
    manifest_rows = []
    assessment_number = 0
    review_number = 0
    for patient_number, patient in enumerate(patients, start=1):
        patient_id = f"MCGH-{patient_number:03d}"
        patient.patient_id = patient_id
        for item in patient.assessments:
            assessment_number += 1
            assessment_id = f"MCGH-A-{assessment_number:03d}"
            age, signs, heart_rate, concern = _observations(item, patient.age, assessment_number)
            decision = evaluate(Assessment(age, signs, heart_rate, concern))
            if decision.outcome != FAMILY[item.code]:
                raise RuntimeError(f"{item.code} produced {decision.outcome!r}, not the scenario family {FAMILY[item.code]!r}. The result was not replaced.")
            if decision.knowledge_base_version != KNOWLEDGE_BASE_VERSION:
                raise RuntimeError("The inference engine returned an unexpected knowledge-base version.")
            item.assessment_id = assessment_id
            item.outcome = decision.outcome
            item.priority = decision.suggested_priority
            assessment_rows.append({
                "assessment_id": assessment_id,
                "patient_id": patient_id,
                "assessment_time": item.assessment_time.strftime("%Y-%m-%d %H:%M:%S"),
                "age": age,
                "unresponsive": _label(signs["R01"]),
                "stridor": _label(signs["R02"]),
                "heavy_bleeding": _label(signs["R03"]),
                "heart_rate": "" if heart_rate is None else heart_rate,
                "clinical_concern": _label(concern),
                "outcome": decision.outcome,
                "suggested_priority": decision.suggested_priority,
                "rule_ids": json.dumps(list(decision.rule_ids)),
                "explanation": json.dumps(list(decision.explanation)),
                "missing_information": json.dumps(list(decision.missing_information)),
                "source_section": decision.source_section,
                "source_url": decision.source_url or IITT_URL,
                "knowledge_base_version": decision.knowledge_base_version,
                "professional_review_required": str(decision.professional_review_required),
                "record_status": "Awaiting professional review",
            })
            for step, action in enumerate(_actions(item.review_plan)):
                review_number += 1
                final_priority = decision.suggested_priority if action == ACCEPT else _override_priority(decision.suggested_priority)
                comment = ACCEPT_COMMENT if action == ACCEPT and step == 0 else OVERRIDE_COMMENT if action == OVERRIDE and step == 0 else LATER_COMMENT
                if step == 1 and action == ACCEPT:
                    comment = LATER_COMMENT
                review_rows.append({
                    "review_id": f"MCGH-R-{review_number:03d}",
                    "assessment_id": assessment_id,
                    "patient_id": patient_id,
                    "review_time": item.review_times[step].strftime("%Y-%m-%d %H:%M:%S"),
                    "reviewer_id": reviewer_ids[reviewer_cursor],
                    "review_action": action,
                    "original_outcome": decision.outcome,
                    "original_priority": decision.suggested_priority,
                    "final_priority": final_priority,
                    "review_comment": comment,
                })
                reviewer_cursor += 1
            manifest_rows.append({
                "patient_id": patient_id,
                "assessment_id": assessment_id,
                "scenario_code": item.code,
                "disposition": item.disposition,
                "review_plan": item.review_plan,
                "demo_ids": ";".join(item.demos),
                "outcome": decision.outcome,
                "suggested_priority": decision.suggested_priority,
                "rule_ids": json.dumps(list(decision.rule_ids)),
                "missing_information": json.dumps(list(decision.missing_information)),
                "assessment_time": item.assessment_time.strftime("%Y-%m-%d %H:%M:%S"),
                "age": age,
            })
        latest = patient.assessments[-1] if patient.assessments else None
        reviewed_latest = bool(latest and latest.review_plan not in {"", "none"})
        patient_rows.append({
            "patient_id": patient_id,
            "age": patient.age,
            "presenting_concern": patient.concern,
            "arrival_time": patient.arrival.strftime("%Y-%m-%d %H:%M:%S"),
            "review_status": "Reviewed" if reviewed_latest else "Awaiting review",
            "suggested_priority": latest.priority if latest else "Not assessed",
        })
        if not patient.assessments:
            manifest_rows.append({
                "patient_id": patient_id,
                "assessment_id": "",
                "scenario_code": "UNASSESSED",
                "disposition": "unassessed",
                "review_plan": "",
                "demo_ids": "",
                "outcome": "",
                "suggested_priority": "Not assessed",
                "rule_ids": "[]",
                "missing_information": "[]",
                "assessment_time": "",
                "age": patient.age,
            })

    professionals = pd.DataFrame([
        {
            "professional_id": professional_id,
            "full_name": name,
            "role": role,
            "department": department,
            "registration_time": (window.start - timedelta(minutes=30 - offset * 5)).strftime("%Y-%m-%d %H:%M:%S"),
            "status": "Active",
        }
        for offset, (professional_id, name, role, department) in enumerate(PROFESSIONALS)
    ])
    patients_frame = pd.DataFrame(patient_rows)
    assessments = pd.DataFrame(assessment_rows)
    reviews = pd.DataFrame(review_rows)
    manifest = pd.DataFrame(manifest_rows)
    marked = project_assessment_review_status(assessments, reviews)
    assessments["record_status"] = marked["record_status"]
    projected = project_registration_summary(patients_frame, assessments, reviews)
    for column in ("review_status", "suggested_priority"):
        mismatch = projected[column].astype(str).ne(patients_frame[column].astype(str))
        if mismatch.any():
            sample = patients_frame.loc[mismatch, ["patient_id", column]].head(8).copy()
            sample["projected"] = projected.loc[mismatch, column].head(8).to_numpy()
            raise RuntimeError(f"Registration {column} does not match the latest-assessment projection.\n{sample.to_string(index=False)}")
    if len(reviews) != TARGETS["reviews"]:
        raise RuntimeError(f"Review count is {len(reviews)}, not {TARGETS['reviews']}.")
    return patients_frame, assessments, reviews, professionals, manifest


def _parse_list(value: object) -> tuple[str, ...] | None:
    text = "" if value is None else str(value).strip()
    if not text or text.lower() == "nan":
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, list):
        return None
    return tuple(str(item) for item in parsed)


def _replay_assessment(row: pd.Series):
    age_text = str(row["age"]).strip()
    age = int(age_text) if age_text else None
    heart_text = str(row["heart_rate"]).strip()
    heart_rate = None if heart_text == "" or heart_text.lower() == "nan" else int(float(heart_text))
    labels = {"Yes": True, "No": False, "Unknown / not assessed": None}
    signs = {"R01": labels[row["unresponsive"]], "R02": labels[row["stridor"]], "R03": labels[row["heavy_bleeding"]]}
    return evaluate(Assessment(age, signs, heart_rate, labels[row["clinical_concern"]]))


def independent_indicators(patients: pd.DataFrame, assessments: pd.DataFrame, reviews: pd.DataFrame, *, now: datetime | None = None) -> dict[str, object]:
    """Count indicators from the tables without calling the analytics page."""
    clock = now or window_for(REFERENCE_DATE).end
    frame = assessments.copy()
    frame["_order"] = range(len(frame))
    frame["_time"] = pd.to_datetime(frame["assessment_time"], errors="coerce")
    ordered = frame.sort_values(["_time", "_order"], kind="mergesort")
    latest_ids = set(ordered.drop_duplicates("patient_id", keep="last")["assessment_id"])
    review_frame = reviews.copy()
    review_frame["_order"] = range(len(review_frame))
    review_frame["_time"] = pd.to_datetime(review_frame["review_time"], errors="coerce")
    pairs = {
        (str(assessment_id), str(patient_id))
        for assessment_id, patient_id in zip(review_frame["assessment_id"], review_frame["patient_id"])
        if str(assessment_id).strip() and str(patient_id).strip()
    }
    reviewed_mask = [(str(assessment_id), str(patient_id)) in pairs for assessment_id, patient_id in zip(frame["assessment_id"], frame["patient_id"])]
    reviewed = int(sum(reviewed_mask))
    pending_mask = [not value for value in reviewed_mask]
    latest_pending = int(sum(is_pending and str(assessment_id) in latest_ids for is_pending, assessment_id in zip(pending_mask, frame["assessment_id"])))
    older_pending = int(sum(pending_mask)) - latest_pending
    rules = [_parse_list(value) for value in frame["rule_ids"]]
    missing = [_parse_list(value) for value in frame["missing_information"]]
    rule_counts: Counter[str] = Counter()
    multiple = 0
    for parsed in rules:
        if parsed and len(parsed) > 1:
            multiple += 1
        if parsed:
            rule_counts.update(parsed)
    missing_rows = sum(bool(parsed) for parsed in missing)
    latest_actions = []
    intervals = []
    record_accept = 0
    record_override = 0
    for assessment_id, patient_id, started in zip(frame["assessment_id"], frame["patient_id"], frame["_time"]):
        matched = review_frame[review_frame["assessment_id"].astype(str).eq(str(assessment_id)) & review_frame["patient_id"].astype(str).eq(str(patient_id))]
        record_accept += int(matched["review_action"].eq(ACCEPT).sum())
        record_override += int(matched["review_action"].eq(OVERRIDE).sum())
        if matched.empty:
            continue
        ordered_reviews = matched.sort_values(["_time", "_order"], kind="mergesort")
        latest_actions.append(str(ordered_reviews.iloc[-1]["review_action"]))
        first_time = ordered_reviews["_time"].dropna().iloc[0] if ordered_reviews["_time"].notna().any() else None
        if first_time is not None and pd.notna(started):
            intervals.append((first_time.to_pydatetime() - started.to_pydatetime()).total_seconds())
    accept = sum(action == ACCEPT for action in latest_actions)
    override = sum(action == OVERRIDE for action in latest_actions)
    outcomes = frame["outcome"].astype(str)
    repeated = int(frame.groupby("patient_id")["assessment_id"].nunique().gt(1).sum())
    pending_intervals = []
    for is_pending, started in zip(pending_mask, frame["_time"]):
        if is_pending and pd.notna(started):
            pending_intervals.append((clock - started.to_pydatetime()).total_seconds())
    return {
        "registered_patients": int(len(patients)),
        "assessed_patients": int(frame["patient_id"].nunique()),
        "unassessed_patients": int(len(patients) - frame["patient_id"].nunique()),
        "total_assessments": int(len(frame)),
        "repeated_patients": repeated,
        "reviewed": reviewed,
        "pending": int(sum(pending_mask)),
        "latest_pending": latest_pending,
        "older_pending": older_pending,
        "red": int(outcomes.str.startswith("Red").sum()),
        "referral": int(outcomes.eq(REFERRAL).sum()),
        "insufficient": int(outcomes.eq(INSUFFICIENT).sum()),
        "multiple_rule_matches": multiple,
        "rule_counts": dict(rule_counts),
        "missing_assessments": missing_rows,
        "complete_assessments": int(len(frame) - missing_rows),
        "latest_accept": accept,
        "latest_override": override,
        "decision_denominator": accept + override,
        "record_acceptances": record_accept,
        "record_overrides": record_override,
        "valid_review_records": int(len(review_frame)),
        "review_intervals": intervals,
        "pending_intervals": pending_intervals,
        "outside_scope": int(((frame["source_section"].astype(str).str.contains("chart scope", case=False)) | (pd.to_numeric(frame["age"], errors="coerce") < 12)).sum()),
    }


def validate_tables(patients: pd.DataFrame, assessments: pd.DataFrame, reviews: pd.DataFrame, professionals: pd.DataFrame, window: Window | None = None) -> list[str]:
    """Return integrity problems. An empty list means the tables passed."""
    window = window or window_for(REFERENCE_DATE)
    problems: list[str] = []
    for name, frame, columns in (
        ("patients", patients, REGISTRATION_COLUMNS),
        ("assessments", assessments, ASSESSMENT_COLUMNS),
        ("reviews", reviews, REVIEW_COLUMNS),
        ("professionals", professionals, PROFESSIONAL_COLUMNS),
    ):
        if list(frame.columns) != columns:
            problems.append(f"{name} columns are {list(frame.columns)}")
    if patients["patient_id"].duplicated().any():
        problems.append("Patient identifiers are not unique.")
    if assessments["assessment_id"].duplicated().any():
        problems.append("Assessment identifiers are not unique.")
    if reviews["review_id"].duplicated().any():
        problems.append("Review identifiers are not unique.")
    if professionals["professional_id"].duplicated().any():
        problems.append("Professional identifiers are not unique.")
    known_patients = set(patients["patient_id"].astype(str))
    known_assessments = set(zip(assessments["assessment_id"].astype(str), assessments["patient_id"].astype(str)))
    known_professionals = set(professionals["professional_id"].astype(str))
    for patient_id in assessments["patient_id"].astype(str):
        if patient_id not in known_patients:
            problems.append(f"Assessment cites unregistered patient {patient_id}.")
            break
    for assessment_id, patient_id, reviewer_id in zip(reviews["assessment_id"], reviews["patient_id"], reviews["reviewer_id"]):
        if (str(assessment_id), str(patient_id)) not in known_assessments:
            problems.append(f"Review {assessment_id}/{patient_id} does not match an assessment.")
            break
        if str(reviewer_id) not in known_professionals:
            problems.append(f"Reviewer {reviewer_id} is not a simulated professional.")
            break
    allowed_outcomes = {RED, REFERRAL, INSUFFICIENT}
    allowed_actions = {ACCEPT, OVERRIDE}
    if set(assessments["outcome"].astype(str)) - allowed_outcomes:
        problems.append("An assessment outcome is outside the current engine outcomes.")
    if set(reviews["review_action"].astype(str)) - allowed_actions:
        problems.append("A review action is outside the application actions.")
    if not assessments["knowledge_base_version"].astype(str).eq(KNOWLEDGE_BASE_VERSION).all():
        problems.append("A knowledge-base version differs from the current version.")
    arrival = pd.to_datetime(patients["arrival_time"])
    assessment_time = pd.to_datetime(assessments["assessment_time"])
    review_time = pd.to_datetime(reviews["review_time"])
    if arrival.isna().any() or assessment_time.isna().any() or review_time.isna().any():
        problems.append("A timestamp could not be parsed.")
    if assessment_time.max() > window.end or review_time.max() > window.end or arrival.max() > window.end:
        problems.append("A timestamp is after the simulation reference time.")
    if arrival.min() < window.start:
        problems.append("A registration is before the simulation period.")
    lookup = assessments.set_index("assessment_id")
    for _, review in reviews.iterrows():
        assessment = lookup.loc[review["assessment_id"]]
        if pd.Timestamp(review["review_time"]) <= pd.Timestamp(assessment["assessment_time"]):
            problems.append(f"Review {review['review_id']} is not after its assessment.")
            break
        if review["original_outcome"] != assessment["outcome"] or review["original_priority"] != assessment["suggested_priority"]:
            problems.append(f"Review {review['review_id']} does not preserve the original recommendation.")
            break
    patient_arrival = patients.set_index("patient_id")["arrival_time"]
    for _, assessment in assessments.iterrows():
        if pd.Timestamp(assessment["assessment_time"]) <= pd.Timestamp(patient_arrival.loc[assessment["patient_id"]]):
            problems.append(f"Assessment {assessment['assessment_id']} is not after registration.")
            break
        decision = _replay_assessment(assessment)
        if decision.outcome != assessment["outcome"] or decision.suggested_priority != assessment["suggested_priority"]:
            problems.append(f"Replay changed the stored recommendation for {assessment['assessment_id']}.")
            break
        if list(decision.rule_ids) != json.loads(assessment["rule_ids"]) or list(decision.missing_information) != json.loads(assessment["missing_information"]):
            problems.append(f"Replay changed rules or missing observations for {assessment['assessment_id']}.")
            break
        if list(decision.explanation) != json.loads(assessment["explanation"]):
            problems.append(f"Replay changed the explanation for {assessment['assessment_id']}.")
            break
    grouped = assessments.sort_values("assessment_time").groupby("patient_id")["assessment_time"].apply(list)
    for patient_id, times in grouped.items():
        parsed = [pd.Timestamp(value) for value in times]
        if parsed != sorted(parsed) or len(parsed) != len(set(parsed)):
            problems.append(f"Assessments for {patient_id} are not in a unique chronological order.")
            break
    review_groups = reviews.sort_values("review_time").groupby("assessment_id")["review_time"].apply(list)
    for assessment_id, times in review_groups.items():
        parsed = [pd.Timestamp(value) for value in times]
        if parsed != sorted(parsed):
            problems.append(f"Reviews for {assessment_id} are not chronological.")
            break
    indicators = independent_indicators(patients, assessments, reviews)
    expected = {
        "registered_patients": TARGETS["patients"],
        "assessed_patients": TARGETS["assessed_patients"],
        "unassessed_patients": TARGETS["unassessed_patients"],
        "total_assessments": TARGETS["assessments"],
        "repeated_patients": TARGETS["repeated_patients"],
        "reviewed": TARGETS["reviewed"],
        "pending": TARGETS["pending"],
        "latest_pending": TARGETS["latest_pending"],
        "older_pending": TARGETS["older_pending"],
        "red": TARGETS["red"],
        "referral": TARGETS["referral"],
        "insufficient": TARGETS["insufficient"],
        "multiple_rule_matches": TARGETS["multiple_rule_matches"],
        "latest_accept": TARGETS["latest_accept"],
        "latest_override": TARGETS["latest_override"],
        "record_acceptances": TARGETS["record_acceptances"],
        "record_overrides": TARGETS["record_overrides"],
        "valid_review_records": TARGETS["reviews"],
    }
    for key, value in expected.items():
        if indicators[key] != value:
            problems.append(f"{key} is {indicators[key]}, expected {value}.")
    return problems


def _summary(patients: pd.DataFrame, assessments: pd.DataFrame, reviews: pd.DataFrame, manifest: pd.DataFrame, window: Window, seed: int) -> dict[str, object]:
    indicators = independent_indicators(patients, assessments, reviews, now=window.end)
    day_counts = pd.to_datetime(assessments["assessment_time"]).dt.date.value_counts().sort_values(ascending=False)
    filter_day = str(day_counts.index[0])
    named = manifest[manifest["demo_ids"].astype(str).str.len().gt(0)][["demo_ids", "patient_id", "assessment_id", "scenario_code", "outcome", "disposition", "review_plan"]]
    return {
        "seed": seed,
        "reference_date": window.reference.isoformat(),
        "period_start": window.start.isoformat(sep=" "),
        "reference_end": window.end.isoformat(sep=" "),
        "knowledge_base_version": KNOWLEDGE_BASE_VERSION,
        "indicators": {key: value for key, value in indicators.items() if not isinstance(value, list)},
        "rule_counts": indicators["rule_counts"],
        "filter_date": filter_day,
        "filter_assessment_count": int(day_counts.iloc[0]),
        "named_cases": named.to_dict(orient="records"),
        "note": "Synthetic demonstration counts, not hospital statistics.",
    }


def assert_safe_output(path: Path) -> Path:
    resolved = path.resolve()
    if resolved == LIVE_DATA_DIR.resolve():
        raise SystemExit("Refusing to write the original demonstration directory.")
    return resolved


def generate(output: Path, seed: int = SEED, reference: date = REFERENCE_DATE) -> dict[str, object]:
    """Create the expanded dataset in `output` and return its summary.

    `seed` changes only the simulated reviewer rotation. Clinical observations
    and inference results stay on the fixed scenario plan.
    """
    destination = assert_safe_output(output)
    window = window_for(reference)
    built = _assemble_patients()
    _assign_times(built, window)
    patients, assessments, reviews, professionals, manifest = _materialise(built, seed, window)
    problems = validate_tables(patients, assessments, reviews, professionals, window)
    if problems:
        raise RuntimeError("Synthetic dataset failed validation:\n- " + "\n- ".join(problems))
    destination.mkdir(parents=True, exist_ok=True)
    save_table(patients, destination / "patients.csv", REGISTRATION_COLUMNS)
    save_table(patients, destination / "patients_backup.csv", REGISTRATION_COLUMNS)
    save_table(assessments, destination / "assessments.csv", ASSESSMENT_COLUMNS)
    save_table(reviews, destination / "professional_reviews.csv", REVIEW_COLUMNS)
    save_table(professionals, destination / "professionals.csv", PROFESSIONAL_COLUMNS)
    manifest.to_csv(destination / "scenario_manifest.csv", index=False)
    summary = _summary(patients, assessments, reviews, manifest, window, seed)
    (destination / "dataset_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def load_generated(output: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    from storage import load_table
    return (
        load_table(output / "patients.csv", REGISTRATION_COLUMNS),
        load_table(output / "assessments.csv", ASSESSMENT_COLUMNS),
        load_table(output / "professional_reviews.csv", REVIEW_COLUMNS),
        load_table(output / "professionals.csv", PROFESSIONAL_COLUMNS),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the isolated MCGH synthetic demonstration dataset.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="Directory for the expanded CSV files. Cannot be the original data directory.")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--reference-date", default=REFERENCE_DATE.isoformat())
    parser.add_argument("--check", action="store_true", help="Validate an existing directory without writing it.")
    args = parser.parse_args()
    output = Path(args.output)
    reference = date.fromisoformat(args.reference_date)
    if args.check:
        window = window_for(reference)
        patients, assessments, reviews, professionals = load_generated(output)
        problems = validate_tables(patients, assessments, reviews, professionals, window)
        if problems:
            raise SystemExit("Validation failed:\n- " + "\n- ".join(problems))
        print(json.dumps(_summary(patients, assessments, reviews, pd.read_csv(output / "scenario_manifest.csv"), window, args.seed), indent=2))
        return
    summary = generate(output, args.seed, reference)
    print(json.dumps({key: summary[key] for key in ("seed", "reference_date", "indicators", "filter_date", "filter_assessment_count")}, indent=2))
    print(f"Wrote the synthetic demonstration dataset to {output.resolve()}")


if __name__ == "__main__":
    main()
