import pandas as pd
import streamlit as st
from datetime import datetime
from pathlib import Path
import importlib
import os

import knowledge_base as knowledge_base_module
import storage as storage_module
import inference_engine as inference_engine_module
import patient_assessment as patient_assessment_module
import review_queue as review_queue_module
import analytics as analytics_module

# Streamlit keeps imported modules across reruns. Reload the knowledge base
# before the engine that executes it, then the pages that display it.
# Keep the original StorageError class so a reload does not break except clauses.
knowledge_base_module = importlib.reload(knowledge_base_module)
_storage_error = getattr(storage_module, "StorageError", None)
storage_module = importlib.reload(storage_module)
if _storage_error is not None:
    storage_module.StorageError = _storage_error
inference_engine_module = importlib.reload(inference_engine_module)
patient_assessment_module = importlib.reload(patient_assessment_module)
review_queue_module = importlib.reload(review_queue_module)
analytics_module = importlib.reload(analytics_module)

from knowledge_base import KNOWLEDGE_BASE
from storage import (
    ASSESSMENT_COLUMNS,
    PROFESSIONAL_COLUMNS,
    REGISTRATION_COLUMNS,
    REVIEW_COLUMNS,
    StorageError,
    load_table,
    next_id,
    project_assessment_review_status,
    project_registration_summary,
    save_table,
    validate_review_target,
)


st.set_page_config(
    page_title="MCGH | Patient Triage IDSS",
    page_icon=":material/local_hospital:",
    layout="wide",
    initial_sidebar_state="auto",
)

C = {
    "background": "#EEF3F7",
    "sidebar": "#F8FAFC",
    "surface": "#FFFFFF",
    "text": "#102A43",
    "muted": "#52677D",
    "border": "#D7E0E8",
    "primary": "#1E5A8A",
    "primary_dark": "#164566",
    "kpi_surface": "#123B5D",
    "kpi_border": "#2A658F",
    "kpi_text": "#FFFFFF",
    "kpi_muted": "#DDEBF4",
    "primary_soft": "#E4F0F8",
}

BASE_DIR = Path(__file__).resolve().parent
_data_override = os.environ.get("MCGH_DATA_DIR", "").strip()
DATA_DIR = Path(_data_override) if _data_override else BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
CSV_FILE = DATA_DIR / "patients.csv"
ASSESSMENT_FILE = DATA_DIR / "assessments.csv"
REVIEW_FILE = DATA_DIR / "professional_reviews.csv"
PROFESSIONAL_FILE = DATA_DIR / "professionals.csv"

DISPLAY_COLUMNS = {
    "patient_id": st.column_config.TextColumn("Patient ID"),
    "age": st.column_config.NumberColumn("Age", format="%d"),
    "presenting_concern": st.column_config.TextColumn("Presenting concern"),
    "arrival_time": st.column_config.DatetimeColumn("Arrival time"),
    "review_status": st.column_config.TextColumn("Review status"),
    "suggested_priority": st.column_config.TextColumn("Suggested priority"),
}

PRIORITY_CELL_STYLES = {
    "High acuity resuscitation area (simulation)": "background-color: #FDE8E7; color: #8B1E1E; font-weight: 700;",
    "High acuity · simulation": "background-color: #FDE8E7; color: #8B1E1E; font-weight: 700;",
    "Professional review required": "background-color: #FFF1CC; color: #6B4500; font-weight: 700;",
    "Professional review": "background-color: #FFF1CC; color: #6B4500; font-weight: 700;",
    "No supported recommendation": "background-color: #EEF2F5; color: #52677D; font-weight: 650;",
    "Not assessed": "background-color: #EEF2F5; color: #52677D; font-weight: 650;",
}


def style_record_table(frame: pd.DataFrame):
    """Add readable semantic color to status and priority cells."""
    def cell_styles(table: pd.DataFrame) -> pd.DataFrame:
        styles = pd.DataFrame("", index=table.index, columns=table.columns)
        for column in ("suggested_priority", "final_priority"):
            if column in table.columns:
                styles[column] = table[column].astype(str).map(PRIORITY_CELL_STYLES).fillna("")
        for column in ("review_status", "record_status"):
            if column in table.columns:
                styles.loc[table[column].astype(str).eq("Reviewed"), column] = "background-color: #E5F4EA; color: #17633A; font-weight: 700;"
                styles.loc[table[column].astype(str).str.contains("Awaiting", na=False), column] = "background-color: #FFF1CC; color: #6B4500; font-weight: 700;"
        if "outcome" in table.columns:
            styles.loc[table["outcome"].astype(str).str.startswith("Red"), "outcome"] = "background-color: #FDE8E7; color: #8B1E1E; font-weight: 700;"
        return styles
    return frame.style.apply(cell_styles, axis=None)


def load_patients() -> pd.DataFrame:
    return load_table(CSV_FILE, REGISTRATION_COLUMNS)


def save_patients(frame: pd.DataFrame) -> None:
    save_table(frame, CSV_FILE, REGISTRATION_COLUMNS)


def load_assessments() -> pd.DataFrame:
    return load_table(ASSESSMENT_FILE, ASSESSMENT_COLUMNS)


def load_reviews() -> pd.DataFrame:
    return load_table(REVIEW_FILE, REVIEW_COLUMNS)


def load_professionals() -> pd.DataFrame:
    return load_table(PROFESSIONAL_FILE, PROFESSIONAL_COLUMNS)


def save_professionals(frame: pd.DataFrame) -> None:
    save_table(frame, PROFESSIONAL_FILE, PROFESSIONAL_COLUMNS)


def _summary_differs(before: pd.DataFrame, after: pd.DataFrame, columns: list[str]) -> bool:
    return not before[columns].astype(str).reset_index(drop=True).equals(after[columns].astype(str).reset_index(drop=True))


def synchronize_review_summaries(
    patient_frame: pd.DataFrame,
    assessment_frame: pd.DataFrame,
    review_frame: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Project the latest assessment onto the registration summary.

    The registration priority remains the system suggestion. A professional
    final priority stays in the review history. A patient is Reviewed only
    when the latest assessment itself has a review.
    """
    summarized = project_registration_summary(patient_frame, assessment_frame, review_frame)
    marked = project_assessment_review_status(assessment_frame, review_frame)
    if _summary_differs(patient_frame, summarized, ["review_status", "suggested_priority"]):
        save_patients(summarized)
    if not assessment_frame.empty and _summary_differs(assessment_frame, marked, ["record_status"]):
        save_table(marked, ASSESSMENT_FILE, ASSESSMENT_COLUMNS)
    return summarized, marked


def save_assessment(record: dict[str, object]) -> str:
    frame = load_assessments()
    assessment_id = next_id(frame, "assessment_id", "MCGH-A")
    record = dict(record)
    record["assessment_id"] = assessment_id
    updated = pd.concat([frame, pd.DataFrame([record])], ignore_index=True)
    save_table(updated, ASSESSMENT_FILE, ASSESSMENT_COLUMNS)
    synchronize_review_summaries(load_patients(), load_assessments(), load_reviews())
    return assessment_id


def save_review(record: dict[str, object]) -> str:
    validate_review_target(record, load_patients(), load_assessments())
    frame = load_reviews()
    review_id = next_id(frame, "review_id", "MCGH-R")
    record = dict(record)
    record["review_id"] = review_id
    updated = pd.concat([frame, pd.DataFrame([record])], ignore_index=True)
    save_table(updated, REVIEW_FILE, REVIEW_COLUMNS)
    synchronize_review_summaries(load_patients(), load_assessments(), load_reviews())
    return review_id


def _open_registered_assessment() -> None:
    patient_id = str(st.session_state.get("registration_notice", "")).strip()
    if patient_id:
        st.session_state["navigation"] = "Patient Assessment"
        st.session_state["assessment_patient"] = patient_id


def _open_queued_assessment(patient_id: str, assessment_id: str) -> None:
    st.session_state["navigation"] = "Patient Assessment"
    st.session_state["assessment_patient"] = patient_id
    st.session_state[f"history_{patient_id}"] = assessment_id


def _open_page(page_name: str) -> None:
    st.session_state["navigation"] = page_name


st.markdown(
    f"""
    <style>
    :root {{
        --mcgh-bg: {C["background"]}; --mcgh-surface: {C["surface"]};
        --mcgh-text: {C["text"]}; --mcgh-muted: {C["muted"]};
        --mcgh-border: {C["border"]}; --mcgh-primary: {C["primary"]};
    }}
    .stApp {{ background: var(--mcgh-bg); color: var(--mcgh-text); overflow-x: hidden; }}
    [data-testid="stAppViewContainer"], section.main {{ overflow-x: hidden; }}
    [data-testid="stHeader"] {{ background: rgba(238, 243, 247, .96); }}
    [data-testid="stSidebar"] {{ background: {C["sidebar"]}; border-right: 1px solid var(--mcgh-border); }}
    [data-testid="stSidebar"][aria-expanded="true"] {{ min-width: 18rem !important; max-width: 18rem !important; }}
    [data-testid="stSidebar"][aria-expanded="false"] {{ min-width: 0 !important; max-width: 0 !important; }}
    [data-testid="stSidebar"] p, [data-testid="stSidebar"] label, [data-testid="stSidebar"] span {{ color: var(--mcgh-text); }}
    [data-testid="stSidebar"] .brand-caption {{ overflow-wrap: anywhere; white-space: normal; }}
    .block-container {{ max-width: 1440px; padding-top: 2rem; padding-bottom: 3rem; }}
    h1, h2, h3, h4, p, label, li {{ color: var(--mcgh-text); }}
    h1, h2, h3 {{ letter-spacing: -.02em; }}
    .brand-mark {{ display: flex; gap: .65rem; align-items: center; color: var(--mcgh-text); font-size: 1.25rem; font-weight: 800; letter-spacing: -.025em; }}
    .brand-icon {{ display: inline-flex; align-items: center; justify-content: center; width: 2rem; height: 2rem; border-radius: .6rem; background: var(--mcgh-primary); color: #fff !important; font-size: 1.1rem; }}
    .brand-caption {{ color: var(--mcgh-muted); font-size: .76rem; line-height: 1.45; margin-top: .45rem; }}
    .page-title {{ color: var(--mcgh-text); font-size: clamp(1.75rem, 3vw, 2.35rem); line-height: 1.1; font-weight: 800; margin: 0; }}
    .page-subtitle {{ color: var(--mcgh-muted); font-size: .98rem; max-width: 70ch; margin-top: .55rem; }}
    .section-label {{ color: var(--mcgh-primary); font-size: .73rem; font-weight: 800; letter-spacing: .1em; text-transform: uppercase; margin-bottom: .35rem; }}
    .info-panel {{ background: var(--mcgh-surface); border: 1px solid var(--mcgh-border); border-radius: 12px; padding: 1rem 1.1rem; min-height: 112px; }}
    .muted-text {{ color: var(--mcgh-muted); }}
    code {{ color: {C["primary_dark"]}; background: {C["primary_soft"]}; border-radius: 4px; padding: 2px 5px; }}
    div[data-testid="stMetric"] {{ background: var(--mcgh-surface); border: 1px solid var(--mcgh-border); border-radius: 12px; padding: 1rem 1.1rem; min-height: 112px; }}
    div[data-testid="stMetric"] label {{ color: var(--mcgh-muted) !important; font-weight: 650; }}
    label[data-testid="stMetricLabel"] div[data-testid="stMarkdownContainer"] {{ white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }}
    label[data-testid="stMetricLabel"] p {{ white-space: normal !important; overflow: visible !important; text-overflow: clip !important; line-height: 1.25; }}
    div[data-testid="stMetric"] [data-testid="stMetricValue"] {{ color: var(--mcgh-text); font-weight: 800; }}
    .st-key-dashboard_kpis, .st-key-queue_kpis {{ margin: .25rem 0 1.8rem; }}
    .st-key-dashboard_kpis div[data-testid="stMetric"], .st-key-queue_kpis div[data-testid="stMetric"] {{ background: {C["kpi_surface"]}; border-color: {C["kpi_border"]}; box-shadow: 0 8px 18px rgba(16, 42, 67, .12); min-height: 108px; }}
    .st-key-dashboard_kpis [data-testid="stMetricLabel"], .st-key-dashboard_kpis [data-testid="stMetricLabel"] *, .st-key-dashboard_kpis [data-testid="stMetricDelta"], .st-key-dashboard_kpis [data-testid="stMetricDelta"] *, .st-key-queue_kpis [data-testid="stMetricLabel"], .st-key-queue_kpis [data-testid="stMetricLabel"] *, .st-key-queue_kpis [data-testid="stMetricDelta"], .st-key-queue_kpis [data-testid="stMetricDelta"] * {{ color: {C["kpi_muted"]} !important; }}
    .st-key-dashboard_kpis [data-testid="stMetricValue"], .st-key-dashboard_kpis [data-testid="stMetricValue"] *, .st-key-queue_kpis [data-testid="stMetricValue"], .st-key-queue_kpis [data-testid="stMetricValue"] * {{ color: {C["kpi_text"]} !important; }}
    div[data-testid="stDataFrame"] {{ background: var(--mcgh-surface); border: 1px solid var(--mcgh-border); border-radius: 10px; overflow: hidden; }}
    .stTextInput input, .stNumberInput input, .stTextArea textarea {{ background: #fff !important; color: var(--mcgh-text) !important; border: 1px solid var(--mcgh-border) !important; border-radius: 8px !important; }}
    div[data-baseweb="select"] > div {{ background: #fff !important; color: var(--mcgh-text) !important; border-color: var(--mcgh-border) !important; border-radius: 8px !important; }}
    div[role="radiogroup"] label {{ color: var(--mcgh-text) !important; }}
    .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{ background: {C["primary"]} !important; color: #fff !important; border: 1px solid {C["primary"]} !important; border-radius: 8px; font-weight: 700; min-height: 2.55rem; }}
    .stButton > button *, .stDownloadButton > button *, .stFormSubmitButton > button * {{ color: #fff !important; }}
    .stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {{ background: {C["primary_dark"]} !important; border-color: {C["primary_dark"]} !important; }}
    .stButton > button:focus-visible, .stDownloadButton > button:focus-visible, .stFormSubmitButton > button:focus-visible, input:focus-visible, textarea:focus-visible, [data-baseweb="select"]:focus-within {{ outline: 3px solid rgba(30, 90, 138, .35) !important; outline-offset: 2px; }}
    div[data-testid="stAlert"] {{ border-radius: 10px; }}
    hr {{ border-color: var(--mcgh-border); }}
    @media (max-width: 760px) {{ [data-testid="stSidebar"][aria-expanded="true"] {{ min-width: 16rem !important; max-width: 16rem !important; }} .block-container {{ padding: 1.2rem 1rem 2.2rem; }} .page-title {{ font-size: 1.8rem;margin-top:10px }} }}
    </style>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown(
        """
        <div class="brand-mark"><span class="brand-icon">✚</span><span>MCGH</span></div>
        <div class="brand-caption">Mogadishu Community General Hospital<br>Patient Triage & Prioritisation IDSS</div>
        """,
        unsafe_allow_html=True,
    )
    st.divider()
    page = st.radio(
        "Navigation",
        ["Dashboard", "Patient Registration", "Patient Assessment", "Professional Review Queue", "Patient Records", "Analytics & Decision Support", "About the System"],
        label_visibility="visible",
        key="navigation",
    )
    st.divider()
    st.caption("Academic prototype")
    st.caption("Simulated data only · 2026")

try:
    patients = load_patients()
    assessments = load_assessments()
    reviews = load_reviews()
    professionals = load_professionals()
except StorageError as error:
    st.error(f"{error} Restore the data file from a copy, then reload this page.", icon=":material/error:")
    st.stop()
patients, assessments = synchronize_review_summaries(patients, assessments, reviews)

PAGE_HEADERS = {
    "Dashboard": ("Patient triage management", "Organising simulated patient information and supporting transparent prioritisation workflows."),
    "Patient Registration": ("Patient registration", "Create a simulated patient record for the assessment workflow."),
    "Patient Assessment": ("Patient assessment", "Review a registered simulated patient and save a source-linked result."),
    "Professional Review Queue": ("Professional review queue", "Review the latest simulated assessment awaiting a professional decision."),
    "Patient Records": ("Patient records and history", "Search registrations, inspect saved assessments, and review decisions."),
    "Analytics & Decision Support": ("Analytics and decision support", "Inspect simulated activity, review decisions, and information completeness."),
    "About the System": ("About the system", "Understand the project purpose, technique, capabilities, and limitations."),
}
page_title, page_subtitle = PAGE_HEADERS[page]
st.markdown(f'<div class="page-title"> </div>', unsafe_allow_html=True)
st.markdown(f'<div class="page-title">{page_title}</div>', unsafe_allow_html=True)
st.markdown(f'<div class="page-subtitle">{page_subtitle}</div>', unsafe_allow_html=True)
st.warning(
    "This academic prototype is for education only. It is not clinically validated and must not be used for real patient-care decisions. All records are simulated; the system does not diagnose or prescribe treatment. Qualified healthcare professionals retain full decision-making authority.",
    icon=":material/warning:",
)

if page == "Dashboard":
    st.subheader("Operations overview")
    figures = analytics_module.dashboard_figures(patients, assessments, reviews)
    registered = figures["registered_patients"]
    completed = figures["total_assessments"]
    awaiting = figures["all_pending_assessments"]
    reviewed = figures["reviewed_assessments"]
    latest_pending = figures["latest_pending_assessments"]
    older_pending = figures["older_pending_assessments"]

    with st.container(key="dashboard_kpis"):
        k1, k2, k3 = st.columns(3)
        k1.metric("Registered patients", f"{registered:,}", help="Registration rows. This is not an assessment count.", border=True)
        k2.metric("Total assessments", f"{completed:,}", help="Every saved assessment row, including older assessments.", border=True)
        k3.metric("Reviewed assessments", f"{reviewed:,}", help="Saved assessments with a review that cites both the assessment ID and the same patient ID. A review that cites only one ID does not count.", border=True)
        k4, k5, k6 = st.columns(3)
        k4.metric("All assessments awaiting review", f"{awaiting:,}", help="Saved assessment rows with no valid review, including older assessments and rows that cannot be matched.", border=True)
        k5.metric("Latest assessments awaiting review", f"{latest_pending:,}", help="Patients whose latest assessment has no valid review. This is the Professional Review Queue population.", border=True)
        k6.metric("Older pending assessments", f"{older_pending:,}", help="Pending assessments that are not the patient's latest assessment. They stay in history and are excluded from the Review Queue.", border=True)
    nav_registration, nav_queue, nav_analytics = st.columns(3)
    nav_registration.button("Open Patient Registration", on_click=_open_page, args=("Patient Registration",), width="stretch", icon=":material/person_add:")
    nav_queue.button("Open Professional Review Queue", on_click=_open_page, args=("Professional Review Queue",), width="stretch", icon=":material/queue:")
    nav_analytics.button("Open Analytics & Decision Support", on_click=_open_page, args=("Analytics & Decision Support",), width="stretch", icon=":material/analytics:")

    left, right = st.columns([1.6, 1], gap="large")
    with left:
        st.markdown("### Recent registrations")
        st.caption("The latest simulated patient registrations.")
        if patients.empty:
            st.info("No patient registrations are available yet. Use Patient Registration to add a simulated record.", icon=":material/inbox:")
        else:
            recent = patients.tail(5).iloc[::-1].copy()
            recent = recent[["patient_id", "age", "presenting_concern", "review_status", "suggested_priority"]]
            recent["suggested_priority"] = recent["suggested_priority"].replace({
                "High acuity resuscitation area (simulation)": "High acuity · simulation",
                "Professional review required": "Professional review",
            })
            recent_display = {
                "patient_id": st.column_config.TextColumn("Patient ID", width="small"),
                "age": st.column_config.NumberColumn("Age", format="%d", width="small"),
                "presenting_concern": st.column_config.TextColumn("Presenting concern", width="medium"),
                "review_status": st.column_config.TextColumn("Review status", width="small"),
                "suggested_priority": st.column_config.TextColumn("Priority", width="medium"),
            }
            table_height = min(260, max(150, 56 + 34 * len(recent)))
            st.dataframe(recent, column_config=recent_display, hide_index=True, width="stretch", height=table_height, alt="Table of the five most recent simulated patient registrations")

    with right:
        st.markdown("### Review status")
        st.caption("Assessment records by review stage.")
        if assessments.empty:
            st.info("Review status will appear after an assessment is saved.", icon=":material/bar_chart:")
        else:
            review_counts = pd.DataFrame({"Review status": ["Awaiting review", "Reviewed"], "Records": [awaiting, reviewed]})
            st.bar_chart(review_counts, x="Review status", y="Records", color=C["primary"], height=200, horizontal=True, alt="Horizontal bar chart showing assessment review status")

    st.markdown("### System information")
    a, b = st.columns(2)
    with a:
        st.markdown('<div class="info-panel"><div class="section-label">Storage layers</div><strong>Separate simulated CSV histories</strong><br><span class="muted-text">Registrations, assessments and professional reviews are stored independently.</span></div>', unsafe_allow_html=True)
    with b:
        st.markdown('<div class="info-panel"><div class="section-label">Decision traceability</div><strong>Source-linked and reviewable</strong><br><span class="muted-text">Each saved assessment keeps its original result, rule IDs, explanation and source reference.</span></div>', unsafe_allow_html=True)
    st.caption("Dashboard indicators describe saved simulated records. They are not clinical performance measures.")
    st.caption("Registered patients counts registration rows. Total assessments, Reviewed assessments, and All assessments awaiting review count every saved assessment row. A review is valid only when it cites both the assessment ID and the same patient ID. This corrects the earlier rule that counted a review citing the assessment ID alone. Latest assessments awaiting review is the Professional Review Queue population. Older pending assessments remain in history and are excluded from that queue. Outcome distributions are on Analytics & Decision Support.")

elif page == "Patient Registration":
    notice = str(st.session_state.get("registration_notice", "")).strip()
    if notice:
        st.success(f"Simulated patient {notice} was registered successfully.", icon=":material/check_circle:")
        st.info("The record has been saved to data/patients.csv. The backup file was not modified.", icon=":material/save:")
        st.button("Assess this patient", type="primary", on_click=_open_registered_assessment, icon=":material/clinical_notes:")
    st.caption("Complete the fields below to add a new academic demonstration record.")
    with st.container(border=True):
        st.markdown("### Registration details")
        with st.form("registration_form", clear_on_submit=True):
            col1, col2 = st.columns(2)
            with col1:
                age = st.number_input("Age", min_value=0, max_value=120, value=18, step=1, help="Whole years only.")
            with col2:
                presenting_concern = st.text_input("Presenting concern", placeholder="e.g. Simulated headache")
            st.caption("A unique patient ID and arrival timestamp will be generated automatically.")
            submitted = st.form_submit_button("Register patient", type="primary", width="stretch", icon=":material/person_add:")
            if submitted:
                if not presenting_concern.strip():
                    st.error("Please enter a presenting concern before registering.", icon=":material/error:")
                else:
                    patient_id = next_id(patients, "patient_id", "MCGH")
                    new_patient = {"patient_id": patient_id, "age": int(age), "presenting_concern": presenting_concern.strip(), "arrival_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "review_status": "Awaiting review", "suggested_priority": "Not assessed"}
                    save_patients(pd.concat([patients, pd.DataFrame([new_patient])], ignore_index=True))
                    st.session_state["registration_notice"] = patient_id
                    st.rerun()
    st.info("This registration form records basic simulated information only. It does not perform a clinical assessment or generate a medical priority.", icon=":material/info:")

elif page == "Patient Assessment":
    patient_assessment_module.render_patient_assessment(
        patients,
        assessments,
        reviews,
        save_assessment,
        save_review,
        professionals,
        save_professionals,
    )

elif page == "Professional Review Queue":
    review_queue_module.render_review_queue(assessments, reviews, _open_queued_assessment)

elif page == "Analytics & Decision Support":
    analytics_module.render_analytics(patients, assessments, reviews, _open_page)

elif page == "Patient Records":
    st.caption("Search registration records, inspect saved assessment history and export one simulated dataset at a time.")
    f1, f2 = st.columns([1.5, 1])
    with f1:
        search = st.text_input("Search records", placeholder="Patient ID or presenting concern", type="search")
    with f2:
        statuses = ["All statuses"] + sorted([status for status in patients["review_status"].fillna("").astype(str).unique().tolist() if status])
        selected_status = st.selectbox("Registration status", statuses)

    filtered = patients.copy()
    if search.strip():
        mask = filtered["patient_id"].astype(str).str.contains(search, case=False, na=False, regex=False) | filtered["presenting_concern"].astype(str).str.contains(search, case=False, na=False, regex=False)
        filtered = filtered[mask]
    if selected_status != "All statuses":
        filtered = filtered[filtered["review_status"].fillna("").astype(str) == selected_status]

    st.metric("Matching registration records", len(filtered), border=True)
    st.caption(f"Showing {len(filtered):,} of {len(patients):,} saved registrations.")
    st.caption("Priority colors: red = high acuity · amber = professional review · grey = not assessed. Status colors: green = reviewed · amber = awaiting review.")
    if filtered.empty:
        st.info("No registration records match the selected search and filter.", icon=":material/search_off:")
    else:
            st.dataframe(style_record_table(filtered), column_config=DISPLAY_COLUMNS, hide_index=True, width="stretch", height=300, alt="Filtered table of simulated patient registrations")

    st.markdown("### Assessment history")
    st.caption("Priority and outcome colors are visual aids; the written labels remain authoritative.")
    assessment_view = assessments.copy()
    if search.strip() and not assessment_view.empty:
        assessment_view = assessment_view[assessment_view["patient_id"].astype(str).str.contains(search, case=False, na=False, regex=False)]
    if assessment_view.empty:
        st.info("No saved assessments match the current search.", icon=":material/history:")
    else:
        st.dataframe(style_record_table(assessment_view), hide_index=True, width="stretch", height=260, alt="Saved simulated assessment history")

    st.markdown("### Professional review history")
    review_view = reviews.copy()
    if search.strip() and not review_view.empty:
        review_view = review_view[review_view["patient_id"].astype(str).str.contains(search, case=False, na=False, regex=False)]
    if review_view.empty:
        st.info("No professional review decisions have been saved for the current search.", icon=":material/rate_review:")
    else:
        st.dataframe(style_record_table(review_view), hide_index=True, width="stretch", height=220, alt="Saved simulated professional review decisions")

    export_scope = st.segmented_control("Export scope", ["Patient registrations", "Assessment history", "Professional reviews"], default="Patient registrations")
    export_frame, export_name = {
        "Patient registrations": (filtered, "mcgh_patient_records.csv"),
        "Assessment history": (assessment_view, "mcgh_assessment_history.csv"),
        "Professional reviews": (review_view, "mcgh_professional_reviews.csv"),
    }[export_scope]
    st.download_button("Export selected CSV", data=export_frame.to_csv(index=False).encode("utf-8"), file_name=export_name, mime="text/csv", width="content", icon=":material/download:")

elif page == "About the System":
    st.caption("A concise overview of the academic project, its technique, evidence and boundaries.")
    with st.container(border=True):
        st.markdown("### Project purpose")
        st.write("Design and development of an Intelligent Patient Triage and Prioritisation Decision Support System for a hypothetical Mogadishu Community General Hospital emergency department.")
    c1, c2 = st.columns(2)
    with c1:
        with st.container(border=True):
            st.markdown("### Technique")
            st.write("A deterministic rule-based expert system demonstrates a source-linked subset of WHO adult IITT criteria for simulated patients aged 12 and older.")
        with st.container(border=True):
            st.markdown("### Current capabilities")
            st.markdown("- Simulated registration and local CSV storage\n- Persistent assessment history\n- Explainable source-linked recommendations\n- Simulated professional acceptance and override history\n- Review queue for the latest unreviewed assessment of each patient\n- Administrative analytics with documented populations and denominators\n- Search, filtering and dataset-specific CSV export")
    with c2:
        with st.container(border=True):
            st.markdown("### Scope")
            st.write("The prototype demonstrates selected red criteria and a transparent review workflow. It does not replace complete triage assessment or professional judgement.")
        with st.container(border=True):
            st.markdown("### Limitations")
            st.markdown("- Simulated cases and identities only\n- No clinical validation or deployment claim\n- Only four IITT red criteria are implemented\n- Registration, assessment and review CSVs are local demonstration storage")

    st.markdown("### Structured knowledge base")
    knowledge_frame = pd.DataFrame([{
        "Rule ID": rule.rule_id,
        "Name": rule.name,
        "Description": rule.description,
        "Condition": rule.condition,
        "Expected outcome": rule.priority_outcome,
        "Explanation": rule.explanation,
        "Source": rule.source_reference,
        "Version": rule.version,
        "Active": rule.active,
    } for rule in KNOWLEDGE_BASE])
    st.dataframe(knowledge_frame, hide_index=True, width="stretch", alt="Structured source-linked knowledge base rules")
    st.caption("The inference engine evaluates these rule definitions directly. Each condition text is stored with its executable predicate, source, and version. Clinical concern remains a prototype referral safeguard and is not an additional WHO rule.")

st.divider()
st.caption("MCGH Patient Triage IDSS · Academic prototype · Simulated data only · 2026")
