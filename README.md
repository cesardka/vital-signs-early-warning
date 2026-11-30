# Remote Vital Signs Early-Warning System

Individual final project for **Applied Computing in Healthcare (2026/2)** — Unisinos.  
Author: **César Hoffmann**

[Final report (PDF)](report/Final_Report_Cesar_Hoffmann.pdf) · [10-minute demo script](DEMO_SCRIPT.md)

> **Academic prototype notice:** This project uses only synthetic data. It does not make medical diagnoses or recommend treatments. Every alert requires human clinical review.

---

## 1. What This Project Does

A patient recovering at home after a respiratory infection can get worse between two medical checks. This monolithic Python prototype simulates a wrist wearable that sends four vital signs every 5 seconds:

- **Heart Rate** (LOINC `8867-4`, `/min`)
- **Oxygen Saturation — SpO2** (LOINC `59408-5`, `%`)
- **Body Temperature** (LOINC `8310-5`, `Cel`)
- **Respiratory Rate** (LOINC `9279-1`, `/min`)

Each reading flows through a complete pipeline:

```text
Simulated Wrist Wearable (app/simulator.py)
        │  HTTP POST JSON (every 5s)
        ▼
FastAPI + Pydantic Validation (app/main.py, app/schemas.py)
        │  Rejects invalid values (HTTP 422), checks signal quality
        ▼
SQLite Local Storage (app/database.py -> data/vitals.db)
        │  Audit trail of readings and alerts
        ▼
Rolling Window Features (app/processing.py -> pandas)
        │  6-reading window (30s): latest, mean, std, delta, missing rate
        ▼
Isolation Forest + Safety Rules (app/model.py -> scikit-learn)
        │  Signal quality gate (>= 0.70) + persistence gate (>= 2 readings)
        ▼
HL7 FHIR R4 Export (app/fhir.py -> Observation & Device JSON)
        │
        ├──▶ Vertical Interactive Demo Page (http://127.0.0.1:8008/)
        └──▶ Streamlit + Plotly Clinical Dashboard (http://127.0.0.1:8501/)
```

---

## 2. Project Structure (Monolith)

```text
vital-signs-early-warning/
├── app/
│   ├── config.py          # Thresholds, LOINC/UCUM codes, window size, DB path
│   ├── schemas.py         # Pydantic request/response models
│   ├── database.py        # SQLite tables and queries
│   ├── simulator.py       # Wrist wearable simulator (library + CLI sender)
│   ├── processing.py      # Rolling window feature calculation with pandas
│   ├── model.py           # Isolation Forest + safety rules + noise gates
│   ├── fhir.py            # HL7 FHIR R4 Observation and Device JSON builders
│   ├── pipeline.py        # End-to-end processing orchestration
│   ├── main.py            # FastAPI REST API + serves vertical HTML demo
│   └── static/demo.html   # Interactive vertical step-by-step walkthrough page
├── dashboard/
│   └── streamlit_app.py   # Clinical monitoring dashboard (Streamlit + Plotly)
├── eval/
│   ├── evaluate_model.py  # Quantitative evaluation across 5 unseen seeds
│   └── results.json       # Saved evaluation metrics
├── tests/
│   └── test_pipeline.py   # Automated pytest checks for the full pipeline
├── report/
│   ├── Final_Report_Cesar_Hoffmann.tex
│   └── Final_Report_Cesar_Hoffmann.pdf
├── Dockerfile
├── docker-compose.yml
├── run_local.sh
└── requirements.txt
```

---

## 3. How to Run

### Option A — Local Python (Recommended for Live Demo)

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
./run_local.sh
```

This starts both interfaces from the same monolith:
- **Vertical Live Pipeline Demo (FastAPI):** `http://127.0.0.1:8008/`
- **Clinical Dashboard (Streamlit + Plotly):** `http://127.0.0.1:8501/`
- **Interactive API Docs (Swagger):** `http://127.0.0.1:8008/docs`

*(You can change ports with `API_PORT=8000 ./run_local.sh`.)*

### Option B — Docker Compose

```bash
docker compose up --build
```

- Vertical Live Pipeline Demo + API: `http://localhost:8000/`
- Clinical Dashboard (Streamlit): `http://localhost:8501/`

### Optional — Run the Wearable Simulator as a Separate CLI Process

```bash
python -m app.simulator --api http://127.0.0.1:8008 --scenario low_spo2_tachycardia --interval 2 --count 6
```

Available scenarios: `normal`, `low_spo2_tachycardia`, `fever`, `subtle_drift`, `bad_signal`, `missing_packets`.

---

## 4. Tests and AI Evaluation

Run the automated test suite:

```bash
pytest -v
```

Run the reproducible AI evaluation (5 unseen seeds, 1,050 readings total, 15 clinical events):

```bash
python eval/evaluate_model.py
```

### Summary of Quantitative Results

| Method | Precision | Recall | F1 | False Alert Rate | Bad-Signal False Alerts | Events Detected | Mean Detection Time |
|---|---:|---:|---:|---:|---:|---:|---:|
| Hybrid (No Gates) | 0.528 | 1.000 | 0.691 | 18.51% | 50 / 50 | 15 / 15 | 5.0 s |
| Safety Rules Only | 1.000 | 0.578 | 0.732 | 0.00% | 0 / 50 | 10 / 15 | 13.0 s |
| Isolation Forest Only | 0.685 | 0.917 | 0.784 | 8.74% | 0 / 50 | 15 / 15 | 10.0 s |
| **Hybrid (Proposed)** | **0.685** | **0.917** | **0.784** | **8.74%** | **0 / 50** | **15 / 15** | **10.0 s** |

Key takeaways:
- The **signal quality gate** (`>= 0.70`) eliminated **100% of bad-signal false alerts** (50/50 down to 0/50).
- **Safety Rules Only** missed all 5 `subtle_drift` events (10/15 detected), while **Isolation Forest + Safety Rules** detected **15/15 events** in an average of **10.0 seconds** (2 consecutive readings).
- Nearly all remaining false alerts (75 of 76) happen during the 25-second recovery tail right after a real event ends, while old abnormal readings remain inside the 6-reading rolling window. During steady normal periods, the false alert rate is **0.0%**.

---

## 5. Privacy, Ethics, and Limitations

- **No personal data:** The prototype uses a synthetic identifier (`patient-sim-001`) and synthetic vital signs.
- **Data minimization (LGPD):** Stores only the vital signs, device metadata, and alert audit trail needed for the demo.
- **Human-in-the-loop:** Every alert displays the anomaly score, trigger reason, signal quality, and a clear disclaimer.
- **Limitations:** Synthetic data cannot prove clinical performance. A real deployment would require clinical validation, regulatory compliance (e.g., ANVISA RDC 657/2022), encryption in transit/at rest, authentication, and real hardware testing.
