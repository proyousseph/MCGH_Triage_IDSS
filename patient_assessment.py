"""Assessment and simulated professional-review UI."""

import json
import re
from datetime import datetime
from typing import Callable

import pandas as pd
import streamlit as st

from inference_engine import Assessment, IITT_TITLE, RED_SIGNS, evaluate
from storage import StorageError, next_id

RESPONSES = {"Unknown / not assessed": None, "Yes": True, "No": False}
REVIEW_ACTIONS = ("Accept system suggestion", "Override suggestion")
OVERRIDE_PRIORITIES = (
    "High acuity resuscitation area (simulation)",
    "Professional review required",
    "No supported recommendation",
)


def registered_age(value) -> int | None:
    """Accept whole-year values, including integral floats from pandas."""
    if pd.isna(value):
        return None
    text = str(value).strip()
    if not re.fullmatch(r"[0-9]+(?:\.0+)?", text):
        return None
    return int(text.split(".")[0])


def _label_for(value: bool | None) -> str:
    return {True: "Yes", False: "No", None: "Unknown / not assessed"}[value]


def _json_list(value: str) -> list[str]:
    try:
        parsed = json.loads(value) if value else []
    except (TypeError, json.JSONDecodeError):
        return []
    return parsed if isinstance(parsed, list) else []


def _assessment_row(assessment_id: str, patient_id: str, age: int | None, signs: dict[str, bool | None], rate: float | None, concern: bool | None, decision) -> dict[str, object]:
    return {
        "assessment_id": assessment_id,
        "patient_id": patient_id,
        "assessment_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "age": "" if age is None else age,
        "unresponsive": _label_for(signs.get("R01")),
        "stridor": _label_for(signs.get("R02")),
        "heavy_bleeding": _label_for(signs.get("R03")),
        "heart_rate": "" if rate is None else rate,
        "clinical_concern": _label_for(concern),
        "outcome": decision.outcome,
        "suggested_priority": decision.suggested_priority,
        "rule_ids": json.dumps(list(decision.rule_ids)),
        "explanation": json.dumps(list(decision.explanation)),
        "missing_information": json.dumps(list(decision.missing_information)),
        "source_section": decision.source_section,
        "source_url": decision.source_url,
        "knowledge_base_version": decision.knowledge_base_version,
        "professional_review_required": str(decision.professional_review_required),
        "record_status": "Awaiting professional review",
    }


def _render_result(record: pd.Series | dict[str, object], *, title: str = "Assessment result") -> None:
    data = record.to_dict() if isinstance(record, pd.Series) else record
    outcome = str(data.get("outcome", "Insufficient information"))
    heart_rate = data.get("heart_rate")
    if heart_rate is None or pd.isna(heart_rate) or str(heart_rate).strip() == "":
        heart_rate = "Unknown / not assessed"
    if outcome.startswith("Red"):
        st.error(outcome, icon=":material/priority_high:")
    elif outcome == "Insufficient information":
        st.warning(outcome, icon=":material/help:")
    else:
        st.info(outcome, icon=":material/medical_services:")
    st.markdown(f"**Outcome: {outcome}**")

    with st.container(border=True):
        st.markdown(f"### {title}")
        assessed = pd.DataFrame(
            {
                "Observation": ["Unresponsive", "Stridor", "Heavy bleeding", "Heart rate", "Clinical concern"],
                "Recorded response": [
                    data.get("unresponsive", "Unknown / not assessed"),
                    data.get("stridor", "Unknown / not assessed"),
                    data.get("heavy_bleeding", "Unknown / not assessed"),
                    heart_rate,
                    data.get("clinical_concern", "Unknown / not assessed"),
                ],
            }
        ).astype(str)
        st.dataframe(assessed, hide_index=True, width="stretch", alt="Assessment observations used by the decision-support result")
        st.markdown(f"**Suggested priority:** {data.get('suggested_priority', 'No supported recommendation')}")
        st.markdown("**Why this result was returned**")
        for reason in _json_list(str(data.get("explanation", "[]"))):
            st.markdown(f"- {reason}")
        rule_ids = ", ".join(_json_list(str(data.get("rule_ids", "[]")))) or "none"
        st.caption(f"Matched rule IDs: {rule_ids}")
        st.caption(f"Knowledge base: {data.get('knowledge_base_version', '')} · Source section: {data.get('source_section', '')}")
        st.markdown(f"Source reference: [{IITT_TITLE}]({data.get('source_url', '')})")


def _render_professional_registration(
    professionals: pd.DataFrame,
    save_professionals: Callable[[pd.DataFrame], None],
) -> None:
    with st.expander("Register a professional reviewer", expanded=professionals.empty):
        st.caption("Add a simulated reviewer before saving a professional decision.")
        with st.form("professional_registration_form", clear_on_submit=True):
            name_col, role_col = st.columns(2)
            with name_col:
                full_name = st.text_input("Professional full name", placeholder="e.g. Amina Hassan")
            with role_col:
                role = st.text_input("Role", placeholder="e.g. Nurse or doctor")
            department = st.text_input("Department", placeholder="e.g. Emergency department")
            submitted = st.form_submit_button("Register professional", type="primary", width="stretch", icon=":material/person_add:")
        if not submitted:
            return
        if not full_name.strip() or not role.strip() or not department.strip():
            st.error("Enter the professional name, role, and department before registering.", icon=":material/error:")
            return
        professional_id = next_id(professionals, "professional_id", "MCGH-P")
        new_record = {
            "professional_id": professional_id,
            "full_name": full_name.strip(),
            "role": role.strip(),
            "department": department.strip(),
            "registration_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "status": "Active",
        }
        save_professionals(pd.concat([professionals, pd.DataFrame([new_record])], ignore_index=True))
        st.success(f"Professional {professional_id} was registered successfully.", icon=":material/check_circle:")
        st.rerun()


def _render_review_panel(
    record: pd.Series | dict[str, object],
    review_history: pd.DataFrame,
    save_review: Callable[[dict[str, object]], str],
    professionals: pd.DataFrame | None = None,
    save_professionals: Callable[[pd.DataFrame], None] | None = None,
) -> None:
    data = record.to_dict() if isinstance(record, pd.Series) else record
    assessment_id = str(data.get("assessment_id", ""))
    prior = review_history[review_history["assessment_id"].astype(str).eq(assessment_id)] if not review_history.empty else review_history
    if not prior.empty:
        st.markdown("### Previous professional decisions")
        st.dataframe(prior, hide_index=True, width="stretch", alt="Previous professional review decisions for this assessment")

    st.markdown("### Professional review")
    st.caption("This simulated review records a human decision separately from the original system recommendation.")
    if professionals is None:
        professionals = pd.DataFrame(columns=["professional_id", "full_name", "role", "department", "registration_time", "status"])
    if save_professionals is not None:
        _render_professional_registration(professionals, save_professionals)
    if professionals.empty:
        st.info("Register a professional reviewer above before saving this review.", icon=":material/person_add:")
        return
    professional_ids = professionals["professional_id"].astype(str).tolist()
    professional_labels = {
        str(row["professional_id"]): f"{row['full_name']} — {row['role']} ({row['department']})"
        for _, row in professionals.iterrows()
    }
    with st.form(f"review_form_{assessment_id}"):
        reviewer_id = st.selectbox(
            "Registered professional",
            professional_ids,
            format_func=lambda value: professional_labels.get(value, value),
            key=f"reviewer_{assessment_id}",
        )
        review_action = st.radio("Review action", REVIEW_ACTIONS, key=f"review_action_{assessment_id}")
        override_priority = st.selectbox("Override priority (used only when overriding)", OVERRIDE_PRIORITIES, key=f"override_priority_{assessment_id}")
        final_priority = str(data.get("suggested_priority", "No supported recommendation"))
        if review_action == "Override suggestion":
            final_priority = override_priority
        review_comment = st.text_area("Review comment", placeholder="Document the simulated review rationale.", key=f"review_comment_{assessment_id}")
        submitted = st.form_submit_button("Save professional review", type="primary", width="stretch", icon=":material/rate_review:", key=f"review_submit_{assessment_id}")
    if not submitted:
        return
    if not review_comment.strip():
        st.error("Enter a review comment before saving the review.", icon=":material/error:")
        return
    try:
        review_id = save_review(
            {
                "assessment_id": assessment_id,
                "patient_id": data.get("patient_id", ""),
                "review_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "reviewer_id": reviewer_id.strip(),
                "review_action": review_action,
                "original_outcome": data.get("outcome", ""),
                "original_priority": data.get("suggested_priority", ""),
                "final_priority": final_priority,
                "review_comment": review_comment.strip(),
            }
        )
    except StorageError as error:
        st.error(str(error), icon=":material/error:")
        return
    st.success(f"Professional review {review_id} was saved without changing the original assessment.", icon=":material/check_circle:")


def render_patient_assessment(
    patients: pd.DataFrame,
    assessment_history: pd.DataFrame,
    review_history: pd.DataFrame,
    save_assessment: Callable[[dict[str, object]], str],
    save_review: Callable[[dict[str, object]], str],
    professionals: pd.DataFrame | None = None,
    save_professionals: Callable[[pd.DataFrame], None] | None = None,
) -> None:
    st.caption("Simulated cases only. This form demonstrates a source-linked subset of the adult IITT red criteria. Results are decision-support suggestions, not clinical decisions.")

    ids = patients["patient_id"].dropna().astype(str).str.strip()
    ids = ids[ids.ne("")]
    unambiguous = ids[~ids.duplicated(keep=False)]
    if len(unambiguous) != len(ids):
        st.warning("Records sharing the same patient ID are unavailable for assessment.", icon=":material/content_copy:")
    if unambiguous.empty:
        st.info("Register a simulated patient with a unique ID to begin.", icon=":material/person_add:")
        return

    options = sorted(unambiguous.tolist())
    requested = st.session_state.get("assessment_patient")
    if str(requested).strip() not in options:
        st.session_state.pop("assessment_patient", None)
    if "assessment_patient" in st.session_state:
        selected = st.selectbox("Simulated patient ID", options, placeholder="Select a registered patient", key="assessment_patient")
    else:
        selected = st.selectbox("Simulated patient ID", options, index=None, placeholder="Select a registered patient", key="assessment_patient")
    if selected is None:
        return
    patient_index = unambiguous[unambiguous.eq(selected)].index[0]
    patient = patients.loc[patient_index]
    age = registered_age(patient["age"])

    age_col, patient_col, concern_col = st.columns(3)
    with age_col:
        st.metric("Registered age", f"{age} years" if age is not None else "Unavailable", border=True)
    with patient_col:
        st.metric("Selected patient", selected, border=True)
    with concern_col:
        st.metric("Presenting concern", str(patient.get("presenting_concern", "Unavailable")), border=True)
    st.caption(f"Registered at: {patient.get('arrival_time', 'Unavailable')} · Registration status: {patient.get('review_status', 'Unavailable')}")

    patient_history = assessment_history[assessment_history["patient_id"].astype(str).eq(selected)] if not assessment_history.empty else assessment_history
    history_choice = "New assessment"
    if not patient_history.empty:
        history_options = ["New assessment"] + patient_history["assessment_id"].astype(str).tolist()[::-1]
        history_choice = st.radio(
            "Assessment history",
            history_options,
            index=1,
            horizontal=True,
            key=f"history_{selected}",
            help="The latest saved assessment is shown automatically. Select New assessment to evaluate this patient again.",
        )

    signs = dict.fromkeys(RED_SIGNS)
    rate = None
    concern = None
    with st.container(border=True):
        st.markdown("### Assessment observations")
        st.caption("Keep unknown responses explicit when a simulated observation has not been assessed.")
        with st.form(f"patient_assessment_{selected}"):
            if age is not None and age >= 12:
                sign_cols = st.columns(len(RED_SIGNS))
                for col, (rule_id, label) in zip(sign_cols, RED_SIGNS.items()):
                    with col:
                        signs[rule_id] = RESPONSES[st.selectbox(label, RESPONSES, key=f"{selected}_{rule_id}")]
                rate_col, concern_col = st.columns(2)
                with rate_col:
                    rate = st.number_input("Simulated heart rate (beats per minute)", min_value=0.0, value=None, step=1.0, help="Leave blank if unknown.", key=f"{selected}_rate")
                with concern_col:
                    concern = RESPONSES[st.selectbox("Clinical concern flagged in the scenario", RESPONSES, key=f"{selected}_concern")]
            submitted = st.form_submit_button("Evaluate and save assessment", type="primary", width="stretch", icon=":material/clinical_notes:")

    result_record = None
    if submitted:
        try:
            decision = evaluate(Assessment(age, signs, rate, concern))
        except ValueError as error:
            st.error(str(error), icon=":material/error:")
            return
        assessment_id = f"MCGH-A-{len(assessment_history) + 1:03d}"
        result_record = _assessment_row(assessment_id, selected, age, signs, rate, concern, decision)
        result_record["assessment_id"] = save_assessment(result_record)
        st.success(f"Assessment {result_record['assessment_id']} was saved to the simulated history.", icon=":material/save:")
        _render_result(result_record)
        _render_review_panel(result_record, review_history, save_review, professionals, save_professionals)
        return

    if history_choice != "New assessment":
        previous = patient_history[patient_history["assessment_id"].astype(str).eq(history_choice)].iloc[0]
        _render_result(previous, title="Saved assessment")
        _render_review_panel(previous, review_history, save_review, professionals, save_professionals)
    else:
        st.info("Submit the assessment to save a source-linked result that can be reopened and reviewed later.", icon=":material/history:")
