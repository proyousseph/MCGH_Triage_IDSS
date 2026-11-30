"""Assessment and simulated professional-review UI."""

import json
import re
from datetime import datetime
from typing import Callable

import pandas as pd
import streamlit as st

from inference_engine import Assessment, IITT_TITLE, RED_SIGNS, evaluate
from knowledge_base import KNOWLEDGE_BASE, SignPresent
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


def _display_text(value: object, fallback: str = "Unknown / not assessed") -> str:
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return fallback
    text = str(value).strip()
    return fallback if text == "" or text.lower() == "nan" else text


def _observation_table(data: dict[str, object]) -> pd.DataFrame:
    observations = []
    responses = []
    for rule in KNOWLEDGE_BASE:
        if isinstance(rule.predicate, SignPresent):
            observations.append(rule.predicate.label)
            responses.append(_display_text(data.get(rule.predicate.storage_field)))
    observations.append("Heart rate")
    responses.append(_display_text(data.get("heart_rate")))
    observations.append("Clinical concern")
    responses.append(_display_text(data.get("clinical_concern")))
    return pd.DataFrame({"Observation": observations, "Recorded response": responses}).astype(str)


def decision_comparison(
    record: pd.Series | dict[str, object],
    reviews: pd.DataFrame,
    patient_assessments: pd.DataFrame,
) -> dict[str, object]:
    """Separate this assessment's system recommendation from its own professional decision."""
    data = record.to_dict() if isinstance(record, pd.Series) else dict(record)
    assessment_id = str(data.get("assessment_id", "")).strip()
    patient_id = str(data.get("patient_id", "")).strip()
    same = reviews.iloc[0:0]
    if reviews is not None and not reviews.empty and "assessment_id" in reviews.columns:
        same = reviews[reviews["assessment_id"].astype(str).str.strip().eq(assessment_id)]
    latest = None if same.empty else same.iloc[-1].to_dict()
    earlier = same.iloc[:-1] if len(same) > 1 else same.iloc[0:0]

    history = patient_assessments if patient_assessments is not None else pd.DataFrame()
    if not history.empty and assessment_id and assessment_id not in set(history["assessment_id"].astype(str)):
        history = pd.concat([history, pd.DataFrame([data])], ignore_index=True)
    elif history.empty and assessment_id:
        history = pd.DataFrame([data])
    patient_rows = history[history["patient_id"].astype(str).str.strip().eq(patient_id)].copy() if not history.empty else history
    latest_assessment_id = assessment_id
    if not patient_rows.empty:
        patient_rows["_time"] = pd.to_datetime(patient_rows["assessment_time"], errors="coerce")
        patient_rows["_order"] = range(len(patient_rows))
        patient_rows = patient_rows.sort_values(["_time", "_order"], na_position="first", kind="mergesort")
        latest_assessment_id = str(patient_rows.iloc[-1]["assessment_id"]).strip()
    reviewed_ids = set()
    if reviews is not None and not reviews.empty and "assessment_id" in reviews.columns:
        reviewed_ids = set(reviews["assessment_id"].astype(str).str.strip())
    previous = reviews.iloc[0:0]
    if reviews is not None and not reviews.empty and not patient_rows.empty:
        other_ids = [str(value).strip() for value in patient_rows["assessment_id"] if str(value).strip() != assessment_id]
        previous = reviews[reviews["assessment_id"].astype(str).str.strip().isin(other_ids)]
    return {
        "assessment_id": assessment_id,
        "system_outcome": _display_text(data.get("outcome"), "Insufficient information"),
        "system_priority": _display_text(data.get("suggested_priority"), "No supported recommendation"),
        "latest_review": latest,
        "earlier_reviews": earlier,
        "latest_assessment_id": latest_assessment_id,
        "latest_assessment_pending": latest_assessment_id not in reviewed_ids,
        "previous_assessment_reviews": previous,
    }


def _render_result(record: pd.Series | dict[str, object], *, title: str = "Assessment result") -> None:
    data = record.to_dict() if isinstance(record, pd.Series) else record
    outcome = _display_text(data.get("outcome"), "Insufficient information")
    if outcome.startswith("Red"):
        st.error(outcome, icon=":material/priority_high:")
    elif outcome == "Insufficient information":
        st.warning(outcome, icon=":material/help:")
    else:
        st.info(outcome, icon=":material/medical_services:")
    st.markdown(f"**Outcome: {outcome}**")

    with st.container(border=True):
        st.markdown(f"### {title}")
        st.caption("System-generated recommendation. A professional decision, when one exists, is shown separately.")
        identity_fields = (
            ("Patient ID", _display_text(data.get("patient_id"), "Unavailable")),
            ("Assessment ID", _display_text(data.get("assessment_id"), "Unavailable")),
            ("Assessment time", _display_text(data.get("assessment_time"), "Unavailable")),
            ("Review status", _display_text(data.get("record_status"), "Awaiting professional review")),
        )
        identity_left, identity_right = st.columns(2)
        for column, fields in ((identity_left, identity_fields[:2]), (identity_right, identity_fields[2:])):
            with column:
                for label, value in fields:
                    with st.container(border=True):
                        st.caption(label)
                        st.markdown(value)
        st.dataframe(_observation_table(data), hide_index=True, width="stretch", alt="Assessment observations used by the decision-support result")
        st.markdown("**System-generated recommendation**")
        st.markdown(f"**Suggested priority:** {_display_text(data.get('suggested_priority'), 'No supported recommendation')}")
        rule_ids = ", ".join(_json_list(str(data.get("rule_ids", "[]")))) or "none"
        st.markdown(f"**Matched rule identifiers:** {rule_ids}")
        st.markdown("**Why this result was returned**")
        for reason in _json_list(str(data.get("explanation", "[]"))):
            st.markdown(f"- {reason}")
        missing = _json_list(str(data.get("missing_information", "[]")))
        if missing:
            st.warning("Missing information: " + ", ".join(missing), icon=":material/help:")
            st.markdown("**Missing information:** " + ", ".join(missing))
        else:
            st.markdown("**Missing information:** none recorded for the supported observations")
        st.markdown(f"**Rule version:** {_display_text(data.get('knowledge_base_version'), 'Unavailable')}")
        st.caption(f"Knowledge source section: {_display_text(data.get('source_section'), 'Unavailable')}")
        st.markdown(f"Knowledge source: [{IITT_TITLE}]({data.get('source_url', '')})")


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


def _render_decision_comparison(
    record: pd.Series | dict[str, object],
    review_history: pd.DataFrame,
    patient_assessments: pd.DataFrame,
) -> None:
    view = decision_comparison(record, review_history, patient_assessments)
    st.markdown("### Recommendation and professional decision")
    system_column, professional_column = st.columns(2)
    with system_column:
        with st.container(border=True):
            st.markdown("**Original system recommendation**")
            st.markdown(f"Outcome: {view['system_outcome']}")
            st.markdown(f"Suggested priority: {view['system_priority']}")
            st.caption(f"Assessment {view['assessment_id']}")
    with professional_column:
        with st.container(border=True):
            st.markdown("**Professional decision for this assessment**")
            latest = view["latest_review"]
            if latest is None:
                st.warning("Awaiting professional review", icon=":material/hourglass_empty:")
                st.markdown("No professional decision has been saved for this assessment.")
            else:
                st.markdown(f"Action: {latest.get('review_action', '')}")
                st.markdown(f"Final recorded priority: {latest.get('final_priority', '')}")
                st.markdown(f"Professional rationale: {latest.get('review_comment', '')}")
                st.caption(f"Attributed reviewer: {latest.get('reviewer_id', '')}")
                st.caption(f"Review timestamp: {latest.get('review_time', '')}")
            st.caption("Reviewer attribution records the profile selected in this simulation. It does not authenticate a person.")
    if view["latest_assessment_pending"] and view["latest_assessment_id"] == view["assessment_id"]:
        st.info(f"The latest assessment {view['assessment_id']} is awaiting professional review.", icon=":material/pending:")
    elif view["latest_assessment_pending"]:
        st.info(
            f"The latest assessment {view['latest_assessment_id']} is awaiting professional review. The professional decision shown here belongs to {view['assessment_id']} and is not the decision for the latest assessment.",
            icon=":material/pending:",
        )
    previous = view["previous_assessment_reviews"]
    if previous is not None and not previous.empty:
        st.markdown("### Previous professional decisions")
        st.markdown("Previous professional decisions belong to other assessments and are not the decision for this assessment.")
        st.caption("These decisions belong to other assessments for this patient. They are not the decision for the assessment shown above.")
        st.dataframe(previous, hide_index=True, width="stretch", alt="Professional decisions saved for earlier assessments of this patient")
    earlier = view["earlier_reviews"]
    if earlier is not None and not earlier.empty:
        st.markdown("### Earlier reviews of this assessment")
        st.caption("The latest professional decision for this assessment is shown above. Earlier saved reviews remain in this history.")
        st.dataframe(earlier, hide_index=True, width="stretch", alt="Earlier professional reviews of this same assessment")


def _render_review_panel(
    record: pd.Series | dict[str, object],
    review_history: pd.DataFrame,
    save_review: Callable[[dict[str, object]], str],
    professionals: pd.DataFrame | None = None,
    save_professionals: Callable[[pd.DataFrame], None] | None = None,
    patient_assessments: pd.DataFrame | None = None,
) -> None:
    data = record.to_dict() if isinstance(record, pd.Series) else record
    assessment_id = str(data.get("assessment_id", ""))
    _render_decision_comparison(record, review_history, patient_assessments if patient_assessments is not None else pd.DataFrame())

    st.markdown("### Professional review")
    st.caption("This simulated review records a human decision separately from the original system recommendation. Selecting a reviewer attributes the record. It does not authenticate the person.")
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
        history_key = f"history_{selected}"
        requested_history = st.session_state.get(history_key)
        if requested_history not in history_options:
            st.session_state.pop(history_key, None)
            history_choice = st.radio(
                "Assessment history",
                history_options,
                index=1,
                horizontal=True,
                key=history_key,
                help="The latest saved assessment is shown automatically. Select New assessment to evaluate this patient again.",
            )
        else:
            history_choice = st.radio(
                "Assessment history",
                history_options,
                horizontal=True,
                key=history_key,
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
        _render_review_panel(result_record, review_history, save_review, professionals, save_professionals, patient_history)
        return

    if history_choice != "New assessment":
        previous = patient_history[patient_history["assessment_id"].astype(str).eq(history_choice)].iloc[0]
        _render_result(previous, title="Saved assessment")
        _render_review_panel(previous, review_history, save_review, professionals, save_professionals, patient_history)
    else:
        st.info("Submit the assessment to save a source-linked result that can be reopened and reviewed later.", icon=":material/history:")
