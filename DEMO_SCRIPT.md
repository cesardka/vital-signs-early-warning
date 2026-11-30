# Presentation & Live Demo Script (10 minutes)

**Project:** Remote Vital Signs Early-Warning System  
**Student:** César Hoffmann (Individual Project)  
**Target time:** ~10 minutes (+ Q&A)

---

## Before Starting the Presentation (1 minute setup)

1. Open terminal in `vital-signs-early-warning/` and run:
   ```bash
   ./run_local.sh
   ```
2. Open two browser tabs side by side:
   - **Tab 1:** `http://127.0.0.1:8008/` (Vertical Live Pipeline Demo)
   - **Tab 2:** `http://127.0.0.1:8501/` (Streamlit Clinical Dashboard)
3. Click **Reset DB** on Tab 1 so you start clean.
4. Keep your IDE open on the `app/` folder for the quick code walkthrough.

---

## Part 1 — Intro & Problem (1 min)

> "Good evening. My project is a **Remote Vital Signs Early-Warning System**. It is an individual software prototype built as a single Python monolith.  
> The problem is simple: a patient recovering at home after a respiratory infection can get worse between two doctor visits. A wrist wearable generates many numbers, but raw numbers alone do not help a nurse act fast, and home sensors often produce bad signal noise.  
> My goal is a small working prototype that receives simulated wearable data, checks signal quality, runs an AI model with safety rules, exports HL7 FHIR R4 JSON, and shows clear alerts for human review. It is **not** a medical device and does not make a diagnosis."

---

## Part 2 — Live Demo on the Vertical Pipeline Page (4 min)

Stay on **Tab 1 (`http://127.0.0.1:8008/`)** and scroll vertically step by step:

1. **Click `Normal` 3 times** (or turn on `Start Auto-Stream` briefly, then stop):
   > "Here at Step 1, you see the simulated wrist wearable sending 4 vital signs—heart rate, SpO2, temperature, and respiratory rate—over HTTP JSON to FastAPI. With normal readings, everything stays green."

2. **Click `Test Invalid (422)`**:
   > "At Step 2, FastAPI and Pydantic validate every packet. If the sensor sends impossible values like SpO2 135% or heart rate 420, Pydantic rejects it with HTTP 422, so bad data never enters the database."

3. **Click `Bad Signal` twice**:
   > "Now I simulate a loose strap: signal quality drops below 0.70 with noisy spikes like SpO2 85% and HR 145. Look at Step 3 and Step 5: SQLite still records the packet for the audit trail, but the **signal quality gate** suppresses the alert and excludes it from the rolling window so we avoid false alarms."

4. **Click `Low SpO2 + HR` ONCE, then scroll down to Step 4 & Step 5**:
   > "Now I trigger a real respiratory event: low SpO2 and high heart rate with good signal quality. On the **first** abnormal reading, Step 5 shows **WATCH (1/2)** — no alert yet, because we wait for 2 consecutive readings to confirm."

5. **Click `Low SpO2 + HR` a SECOND time, scroll through Steps 3, 4, 5, 6**:
   > "On the second reading, the system confirms the alert!  
   > - **Step 3 (SQLite):** stores both readings and the alert in `data/vitals.db`.  
   > - **Step 4 (pandas):** computes the 6-reading rolling window: latest, mean, std, trend delta, and missing rate.  
   > - **Step 5 (scikit-learn Isolation Forest + Safety Rules):** shows the anomaly score, the breached thresholds, and a clear human-readable reason for the nurse.  
   > - **Step 6 (HL7 FHIR R4):** maps the exact same event into standard FHIR R4 `Observation` JSON with LOINC codes (`59408-5`, `8867-4`, `8310-5`, `9279-1`), UCUM units, and a `Device` resource."

---

## Part 3 — Clinical Dashboard (1.5 min)

Switch to **Tab 2 (`http://127.0.0.1:8501/`)** and click **Refresh Data**:

> "This is the clinician view built with Streamlit and Plotly. It reads the exact same SQLite database and FastAPI endpoints. Here a nurse sees the vital-sign trends with red safety lines, the Isolation Forest anomaly score over time, the alert timeline with reasons and signal quality, and can inspect or download the FHIR R4 Bundle JSON."

---

## Part 4 — Quick Code Walkthrough & Evaluation (2.5 min)

Show the folder tree in your IDE (`app/`, `dashboard/`, `eval/`, `tests/`):

1. `app/simulator.py` — generates the 6 repeatable scenarios (`normal`, `low_spo2_tachycardia`, `fever`, `subtle_drift`, `bad_signal`, `missing_packets`).
2. `app/main.py` & `app/schemas.py` — FastAPI routes + Pydantic range validation.
3. `app/processing.py` — filters out low-quality readings and builds 17 pandas rolling features.
4. `app/model.py` — `IsolationForest` trained on normal baseline + safety rules + signal quality & 2-reading persistence gates.
5. `app/fhir.py` — maps readings to FHIR R4 `Observation` and `Device`.
6. **Evaluation & Tests (30 sec):**
   > "I have 6 automated `pytest` tests checking validation, persistence, bad-signal suppression, missing packets, and FHIR structure.  
   > In `eval/evaluate_model.py`, I tested 5 unseen seeds (1,050 readings, 15 events):  
   > - Without gates, bad signal caused **50/50 false alerts** (18.5% FAR). With the quality gate, bad-signal false alerts dropped to **0/50**.  
   > - Safety rules alone missed all 5 subtle multivariate drift events (10/15 detected).  
   > - Our hybrid model detected **15/15 events** in **10 seconds** on average. Most remaining false alerts happen right after an event ends because of the 30-second rolling window tail."

---

## Part 5 — Privacy, Limitations & Wrap-up (1 min)

> "For privacy and ethics (LGPD): the prototype uses only synthetic data (`patient-sim-001`), stores only minimal fields, shows signal quality and reasons on every alert, and requires human review.  
> Main limitations: synthetic data cannot prove real clinical performance, and a real clinical tool would need validation, ANVISA/regulatory review, TLS/authentication, and real wearable integration. Thank you—I am ready for questions."

---

## Quick Q&A Cheat Sheet

- **Why Isolation Forest + safety rules instead of only one?**  
  Safety rules are transparent and catch single extreme values, but missed all 5/5 subtle multivariate drift events. Isolation Forest catches combined shifts across 4 vital signs; safety rules keep the alert reason easy for a clinician to read.
- **Why did you still have 8.7% false alert rate?**  
  75 of the 76 false alerts happen in the 25 seconds right after a real event stops, because old abnormal readings are still inside the 6-reading rolling window. During steady normal periods, the false alert rate is 0.0%.
- **Why a monolith with SQLite and HTTP?**  
  This is an individual prototype. A monolith with FastAPI, SQLite, Streamlit, and Docker Compose keeps the full IoT-to-AI-to-FHIR loop simple, fast to run, and easy to reproduce on any machine.
