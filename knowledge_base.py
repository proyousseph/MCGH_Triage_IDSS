"""Single source for the demonstrated adult IITT rules and their executable conditions."""

from dataclasses import dataclass


IITT_TITLE = "Interagency Integrated Triage Tool: Age ≥12"
IITT_URL = "https://cdn.who.int/media/docs/default-source/integrated-health-services-%28ihs%29/csy/iitt/iitt_adult.pdf"
KNOWLEDGE_BASE_VERSION = "mcgh-iitt12-subset-1.0"


@dataclass(frozen=True)
class SignPresent:
    """Match when the named observation is marked present."""

    sign_id: str
    label: str
    storage_field: str

    def match_explanation(self, signs: dict[str, bool | None], heart_rate: float | None) -> str | None:
        if signs.get(self.sign_id) is True:
            return f"{self.label} was marked present."
        return None


@dataclass(frozen=True)
class HeartRateOutside:
    """Match when heart rate is strictly below `below` or strictly above `above`."""

    below: float
    above: float
    label: str = "Heart rate"

    def match_explanation(self, signs: dict[str, bool | None], heart_rate: float | None) -> str | None:
        if heart_rate is not None and (heart_rate < self.below or heart_rate > self.above):
            return f"Heart rate {heart_rate:g} bpm meets the red criterion (<{self.below:g} or >{self.above:g} bpm)."
        return None


@dataclass(frozen=True)
class Rule:
    rule_id: str
    name: str
    description: str
    condition: str
    priority_outcome: str
    explanation: str
    source_reference: str
    source_url: str
    source_section: str
    version: str
    predicate: SignPresent | HeartRateOutside
    active: bool = True


def _rule(rule_id: str, name: str, description: str, condition: str, explanation: str, source_section: str, predicate: SignPresent | HeartRateOutside) -> Rule:
    return Rule(
        rule_id,
        name,
        description,
        condition,
        "High acuity resuscitation area (simulation)",
        explanation,
        IITT_TITLE,
        IITT_URL,
        source_section,
        KNOWLEDGE_BASE_VERSION,
        predicate,
    )


KNOWLEDGE_BASE = (
    _rule(
        "R01",
        "Unresponsive",
        "Unresponsive patient",
        "Unresponsive is marked present",
        "Unresponsive is a red criterion in the selected adult IITT Step 1 subset.",
        "Step 1 — Red criteria",
        SignPresent("R01", "Unresponsive", "unresponsive"),
    ),
    _rule(
        "R02",
        "Stridor",
        "Stridor",
        "Stridor is marked present",
        "Stridor is a red criterion in the selected adult IITT Step 1 subset.",
        "Step 1 — Airway and breathing",
        SignPresent("R02", "Stridor", "stridor"),
    ),
    _rule(
        "R03",
        "Heavy bleeding",
        "Heavy bleeding",
        "Heavy bleeding is marked present",
        "Heavy bleeding is a red criterion in the selected adult IITT Step 1 subset.",
        "Step 1 — Circulation",
        SignPresent("R03", "Heavy bleeding", "heavy_bleeding"),
    ),
    _rule(
        "R04",
        "High-risk heart rate",
        "High-risk heart rate",
        "Heart rate is below 50 or above 150 beats per minute",
        "The selected adult IITT Step 1 subset identifies HR <50 or >150 as a red criterion.",
        "Step 1 — Circulation",
        HeartRateOutside(50, 150),
    ),
)


RULES_BY_ID = {rule.rule_id: rule for rule in KNOWLEDGE_BASE}
