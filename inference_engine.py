"""Deterministic assessment of the rules defined in the knowledge base."""

from dataclasses import dataclass
from math import isfinite

from knowledge_base import (
    IITT_TITLE,
    IITT_URL,
    KNOWLEDGE_BASE,
    KNOWLEDGE_BASE_VERSION,
    RULES_BY_ID,
    HeartRateOutside,
    SignPresent,
)


RED_SIGNS = {
    rule.predicate.sign_id: rule.predicate.label
    for rule in KNOWLEDGE_BASE
    if rule.active and isinstance(rule.predicate, SignPresent)
}


@dataclass(frozen=True)
class Assessment:
    age: int | None
    signs: dict[str, bool | None]
    heart_rate: float | None
    clinical_concern: bool | None


@dataclass(frozen=True)
class Decision:
    outcome: str
    explanation: tuple[str, ...]
    source_section: str
    rule_ids: tuple[str, ...] = ()
    source_url: str = IITT_URL
    knowledge_base_version: str = KNOWLEDGE_BASE_VERSION
    suggested_priority: str = "No supported recommendation"
    missing_information: tuple[str, ...] = ()
    professional_review_required: bool = True


def unknown_observations(assessment: Assessment) -> tuple[str, ...]:
    """List supported observations that were not supplied. Unknown is not absence."""
    missing: list[str] = []
    for rule in KNOWLEDGE_BASE:
        if not rule.active:
            continue
        predicate = rule.predicate
        if isinstance(predicate, SignPresent) and assessment.signs.get(predicate.sign_id) is None:
            missing.append(predicate.label)
        elif isinstance(predicate, HeartRateOutside) and assessment.heart_rate is None:
            missing.append(predicate.label)
    if assessment.clinical_concern is None:
        missing.append("Clinical concern")
    return tuple(missing)


def _matched_rules(assessment: Assessment) -> dict[str, str]:
    matches: dict[str, str] = {}
    for rule in KNOWLEDGE_BASE:
        if not rule.active:
            continue
        message = rule.predicate.match_explanation(assessment.signs, assessment.heart_rate)
        if message:
            matches[rule.rule_id] = message
    return matches


def evaluate(assessment: Assessment) -> Decision:
    """Evaluate the knowledge-base rules; never down-triage a patient."""
    age = assessment.age
    if age is None:
        return Decision(
            "Insufficient information",
            ("Age is unavailable.",),
            "Chart scope",
            missing_information=("Age",),
        )
    if type(age) is not int or age < 0:
        raise ValueError("Age must be a nonnegative whole number.")
    if age < 12:
        return Decision(
            "Professional review required",
            ("The simulated patient is outside the scope of the age ≥12 chart.",),
            "Chart scope",
            suggested_priority="Professional review required",
        )

    if assessment.signs.keys() != RED_SIGNS.keys():
        raise ValueError("Supply one response per displayed sign.")
    if any(type(value) is not bool and value is not None for value in assessment.signs.values()):
        raise ValueError("Each sign must be present, absent or unknown.")
    if type(assessment.clinical_concern) is not bool and assessment.clinical_concern is not None:
        raise ValueError("Clinical concern must be present, absent or unknown.")

    rate = assessment.heart_rate
    if rate is not None and (type(rate) not in (int, float) or not isfinite(rate) or rate <= 0):
        raise ValueError("Heart rate must be a finite positive number in beats per minute.")

    matches = _matched_rules(assessment)
    missing = unknown_observations(assessment)
    if matches:
        priority = RULES_BY_ID[next(iter(matches))].priority_outcome
        return Decision(
            "Red criterion matched (simulation)",
            tuple(matches.values()),
            "Step 1",
            tuple(matches),
            suggested_priority=priority,
            missing_information=missing,
            professional_review_required=True,
        )

    if assessment.clinical_concern is True:
        reasons = ["Clinical concern was flagged. The prototype uses it as a referral safeguard; this is not an additional WHO rule."]
        if missing:
            reasons.append("Missing observations: " + ", ".join(missing) + ".")
        return Decision(
            "Professional review required",
            tuple(reasons),
            "Step 3 (clinical concern), plus prototype safeguard",
            suggested_priority="Professional review required",
            missing_information=missing,
        )

    if missing:
        return Decision(
            "Insufficient information",
            tuple(f"{label} is unknown." for label in missing),
            "Step 1 (selected criteria), plus prototype completeness check",
            missing_information=missing,
        )

    return Decision(
        "Professional review required",
        ("All displayed checks were completed. Further criteria must be assessed by a professional.",),
        "Steps 1–3 (full chart), plus prototype safeguard",
        suggested_priority="Professional review required",
    )
