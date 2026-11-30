# MCGH Patient Triage and Prioritisation IDSS

Academic Streamlit application for Mogadishu Community General Hospital (MCGH).
The project demonstrates simulated patient registration, triage assessment,
transparent rule-based prioritisation, professional review, and CSV-based
history. It is not a clinical system and must not be used for real patient-care
decisions.

## What the system does

The application follows this workflow:

```text
Register patient
    -> Select patient
    -> Enter simulated observations
    -> Evaluate and save assessment
    -> View outcome and explanation
    -> Register/select professional reviewer
    -> Accept or override the suggestion
    -> Save professional review
    -> Dashboard, review queue, analytics, and records update
```

The pages are:

1. **Dashboard** - registration rows, all saved assessments, reviewed and
   pending assessments, the latest-assessment queue count, and older pending
   assessments. A review counts only when it cites both the assessment ID and
   the same patient ID.
2. **Patient Registration** - creates a simulated patient ID and saves the
   registration.
3. **Patient Assessment** - evaluates the selected patient using the supported
   simulated triage criteria.
4. **Professional Review Queue** - lists the latest unreviewed assessment for
   each patient and opens that assessment for the existing professional review.
   This is an academic administration workflow, not clinical scheduling.
5. **Patient Records** - searches registrations, names the actual latest
   assessment, and shows the assessment and review timeline.
6. **Analytics & Decision Support** - calculates documented activity, outcome,
   review, completeness, and administrative timing indicators, and compares
   the original suggestion with the latest professional decision. Filters do not
   redefine the registration count or the patient's current assessment.
7. **About the System** - explains the purpose, technique, capabilities, and
   limitations.

Professional registration is available inside the Professional Review section
of the Patient Assessment page.

## Safety and academic scope

All records and identities are simulated. The application does not diagnose,
prescribe treatment, validate professional licences, or replace clinical
judgement. A qualified healthcare professional must retain decision-making
authority in any real setting.

## Project structure

```text
MCGH_Triage_IDSS/
├── app.py                         # Streamlit entry point and page routing
├── patient_assessment.py          # Assessment and professional-review UI
├── review_queue.py                # Latest-assessment professional review queue
├── analytics.py                   # Dashboard figures and analytics indicators
├── inference_engine.py            # Deterministic assessment rules
├── knowledge_base.py              # Versioned, source-linked rules
├── storage.py                     # Defensive CSV loading and saving
├── requirements.txt               # Pinned Python dependencies
├── scripts/generate_demo_data.py  # Reproducible expanded synthetic dataset
├── data/
│   ├── patients.csv               # Original simulated registrations
│   ├── patients_backup.csv        # Original registration backup
│   ├── assessments.csv             # Original saved assessment history
│   ├── professional_reviews.csv   # Original review history
│   ├── professionals.csv          # Original simulated reviewers
│   └── demo_expanded/             # Separate expanded demonstration dataset
├── tests/                         # Automated tests
├── docs/                          # Architecture and supporting documentation
├── .streamlit/config.toml         # Light Streamlit theme
├── .env.example                   # Environment-file template
└── README.md                      # This guide
```

## Requirements

- Windows PowerShell
- Python 3.13.2, which is the environment used by the automated tests
- Internet access for the first dependency installation

The supported runtime is `.venv-py313`, created with Python 3.13. A separate
`.venv` folder may exist from an earlier Python 3.14 attempt. It is not the
runtime, and it is not deleted automatically. Install the pinned libraries
with the Python 3.13 environment:

```powershell
.\.venv-py313\Scripts\python.exe -m pip install -r requirements.txt
```

The main packages used by the application include:

- `streamlit` - web application interface
- `pandas` - table and CSV processing
- `altair` - chart support used by Streamlit
- `numpy`, `pyarrow`, and related packages - data and Streamlit support

## First-time setup in PowerShell

Open PowerShell and move to the project folder:

```powershell
cd C:\Users\Yusuf\Documents\Projects\IntelligentDecisionSupportSystem
```

### Option A: use the existing project virtual environment

Check Python and Streamlit:

```powershell
.\.venv-py313\Scripts\python.exe --version
.\.venv-py313\Scripts\streamlit.exe version
```

Install the pinned dependencies:

```powershell
.\.venv-py313\Scripts\python.exe -m pip install -r requirements.txt
```

This option does not require virtual-environment activation and is the most
reliable option for this project.

### Option B: create the Python 3.13 virtual environment

Use this if `.venv-py313` is missing. This does not remove an older `.venv` folder.

```powershell
cd C:\Users\Yusuf\Documents\Projects\IntelligentDecisionSupportSystem
py -3.13 -m venv .venv-py313
.\.venv-py313\Scripts\python.exe -m pip install --upgrade pip
.\.venv-py313\Scripts\python.exe -m pip install -r requirements.txt
```

Optional activation:

```powershell
.\.venv-py313\Scripts\Activate.ps1
```

If PowerShell blocks activation, use the direct `.venv-py313\Scripts\...` commands
above. Alternatively, allow activation only for the current PowerShell
process:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv-py313\Scripts\Activate.ps1
```

The process-scoped setting disappears when that PowerShell window closes.

## Creating the `.env` file

The current application does not require passwords, API keys, or external
services. Therefore, no real secret is needed to run it.

To create the optional environment file in PowerShell:

```powershell
New-Item -Path .env -ItemType File -Force
```

To create it from the supplied template:

```powershell
Copy-Item .env.example .env
```

The current `.env.example` is intentionally empty except for comments. Do not
put passwords, API keys, or personal information in the file. The app currently
does not read `.env`; adding a variable there will not change application
behaviour unless the Python code is explicitly updated to use it.

Never commit a real `.env` file to source control.

## Run the application

### Easiest method

Double-click `run_app.bat`. It creates the virtual environment and installs
the pinned libraries if needed, then starts the application.

### Run with the standard Python command

Activate the project virtual environment first:

```powershell
cd C:\Users\Yusuf\Documents\Projects\IntelligentDecisionSupportSystem
.\.venv-py313\Scripts\Activate.ps1
python -m streamlit run app.py
```

If the environment is already activated, use:

```powershell
python -m streamlit run app.py
```

From the project folder:

```powershell
cd C:\Users\Yusuf\Documents\Projects\IntelligentDecisionSupportSystem
.\.venv-py313\Scripts\streamlit.exe run app.py
```

Streamlit normally opens a browser automatically. If it does not, open:

```text
http://localhost:8501
```

To run on another port:

```powershell
.\.venv-py313\Scripts\streamlit.exe run app.py --server.port=8502
```

### Choose a demonstration dataset

The original demonstration files stay in `data/`. The expanded synthetic dataset
stays in `data/demo_expanded/`. The sidebar caption shows which folder is loaded.
Do not point `MCGH_DATA_DIR` at `data/` in order to replace the original files.

Original demonstration dataset, from the project folder:

```powershell
Remove-Item Env:MCGH_DATA_DIR -ErrorAction SilentlyContinue
.\.venv-py313\Scripts\streamlit.exe run app.py --server.port=8501
```

Expanded demonstration dataset, on its own port:

```powershell
$env:MCGH_DATA_DIR = "C:\Users\Yusuf\Documents\Projects\IntelligentDecisionSupportSystem\data\demo_expanded"
.\.venv-py313\Scripts\streamlit.exe run app.py --server.port=8507
```

Regenerate the expanded dataset without touching the original files:

```powershell
.\.venv-py313\Scripts\python.exe scripts\generate_demo_data.py --output data\demo_expanded --seed 6401 --reference-date 2026-11-29
```

The expanded records are simulated teaching cases. They are not hospital statistics.

To run without opening a browser, useful for testing:

```powershell
.\.venv-py313\Scripts\streamlit.exe run app.py --server.headless=true --server.port=8502
```

Stop the running app with `Ctrl+C` in the PowerShell window.

## How to use the application

### Register a patient

1. Open **Patient Registration**.
2. Enter age.
3. Enter the presenting concern.
4. Click **Register patient**.
5. Record the generated patient ID.

New patients initially show `Awaiting review` and `Not assessed`.

### Evaluate a patient

1. Open **Patient Assessment**.
2. Select a simulated patient ID.
3. Check the displayed age and presenting concern.
4. Enter the observations.
5. Choose `Yes`, `No`, or `Unknown / not assessed`.
6. Enter heart rate if it has been measured.
7. Click **Evaluate and save assessment**.

`No` means the condition was checked and not observed. `Unknown / not
assessed` means the information is unavailable; it is not treated as `No`.

### Register and use a professional reviewer

1. Open a saved assessment.
2. Scroll to **Professional review**.
3. Expand **Register a professional reviewer**.
4. Enter full name, role, and department.
5. Click **Register professional**.
6. Select the registered professional.
7. Choose **Accept system suggestion** or **Override suggestion**.
8. Select an override priority only when overriding.
9. Enter a review comment.
10. Click **Save professional review**.

After saving, the patient summary changes to `Reviewed`, the final priority is
shown in Patient Records, and the Dashboard review counts update. The original
assessment remains available for comparison and audit.

## Supported simulated rules

| Rule | Condition | Result |
|---|---|---|
| R01 | Unresponsive is marked Yes | Red criterion matched |
| R02 | Stridor is marked Yes | Red criterion matched |
| R03 | Heavy bleeding is marked Yes | Red criterion matched |
| R04 | Heart rate is below 50 or above 150 BPM | Red criterion matched |

The simulated red-criterion priority is:

```text
High acuity resuscitation area (simulation)
```

Other outcomes include `Professional review required` and `Insufficient
information`.

## Run tests and checks

Compile the project files:

```powershell
.\.venv-py313\Scripts\python.exe -m py_compile app.py patient_assessment.py inference_engine.py knowledge_base.py storage.py
```

Run the complete test suite:

```powershell
.\.venv-py313\Scripts\python.exe -m unittest discover -s tests -v
```

Run the suite with `.venv-py313` so the application and the tests use the same
interpreter. The tests cover rule evaluation, the shared knowledge base,
validation, assessment persistence, professional review, CSV storage, and the
pinned Python environment.

Check the installed versions:

```powershell
.\.venv-py313\Scripts\python.exe --version
.\.venv-py313\Scripts\streamlit.exe version
```

## Common problems

### `streamlit` is not recognised

Use the project executable instead of the global command:

```powershell
.\.venv-py313\Scripts\streamlit.exe run app.py
```

### A package is missing

Reinstall the pinned requirements:

```powershell
.\.venv-py313\Scripts\python.exe -m pip install -r requirements.txt
```

### The browser shows an old page or old error

1. Stop Streamlit with `Ctrl+C`.
2. Start it again from the project folder.
3. Refresh the browser page.

```powershell
.\.venv-py313\Scripts\streamlit.exe run app.py
```

### The port is already in use

Run on another port:

```powershell
.\.venv-py313\Scripts\streamlit.exe run app.py --server.port=8502
```

### A patient review is not visible

Confirm that:

1. The assessment was saved.
2. A professional was registered.
3. A professional was selected.
4. A review comment was entered.
5. **Save professional review** was clicked.

Then refresh the Dashboard and Patient Records pages.

## Storage and backup warning

Patient registrations, assessments, professional reviews, and professionals
are stored as local CSV files in `data/`. The application uses atomic writes
for its active CSV files and does not intentionally modify
`data/patients_backup.csv`.

Before manually editing or deleting data files, make a copy of the entire
`data` folder.

## Development notes

- Keep the light theme in `.streamlit/config.toml`.
- Use native Streamlit widgets where possible.
- Keep warning text readable with dark text on the pale amber surface.
- Preserve the existing CSV field names.
- Keep all assessment rules, thresholds, source references, and outcomes
  unchanged unless the academic requirements explicitly change.
- Add tests when changing workflow or persistence behaviour.
