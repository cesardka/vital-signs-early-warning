import json
import os
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from plotly.subplots import make_subplots

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import CLINICAL_DISCLAIMER, MIN_SIGNAL_QUALITY, SAFETY_LIMITS
from app.database import get_recent_alerts, get_recent_readings, init_db
from app.fhir import build_fhir_device, build_fhir_observations
from app.simulator import SCENARIOS

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")
DEMO_PUBLIC_URL = os.getenv("DEMO_PUBLIC_URL", API_BASE_URL).rstrip("/")

st.set_page_config(
    page_title="Remote Vital Signs Early-Warning Dashboard",
    layout="wide",
)

init_db()

st.caption("REMOTE MONITORING  /  SIMULATED PATIENT")
st.title("Vital signs at a glance")
st.caption(CLINICAL_DISCLAIMER)


def call_api_or_none(method: str, path: str, **kwargs):
    try:
        resp = requests.request(method, f"{API_BASE_URL}{path}", timeout=3, **kwargs)
        if resp.ok:
            return resp.json()
    except requests.RequestException:
        return None
    return None


with st.sidebar:
    st.header("Demo Controls")
    st.markdown(f"[Open Vertical Pipeline Demo ↗]({DEMO_PUBLIC_URL}/)")
    scenario = st.selectbox("Wearable scenario", list(SCENARIOS), index=0)

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("Send 1 Reading", use_container_width=True):
            res = call_api_or_none("POST", f"/api/simulate/step?scenario={scenario}")
            if res is None:
                st.error("API offline. Start FastAPI on port 8000.")
            else:
                st.rerun()
    with col_b:
        if st.button("Send 3 Readings", use_container_width=True):
            ok = True
            for _ in range(3):
                if call_api_or_none("POST", f"/api/simulate/step?scenario={scenario}") is None:
                    ok = False
                    break
            if not ok:
                st.error("API offline. Start FastAPI on port 8000.")
            else:
                st.rerun()

    if st.button("Refresh Data", use_container_width=True):
        st.rerun()

    with st.expander("Clear demo history"):
        confirmed = st.checkbox("Delete all stored readings and alerts")
        if st.button("Confirm reset", disabled=not confirmed):
            if call_api_or_none("POST", "/api/reset") is None:
                st.error("Reset failed. Check the API.")
            else:
                st.rerun()

    st.divider()
    st.caption("Safety Limits")
    st.caption(
        "SpO2 < 92% | HR > 110 or < 45 bpm | Temp >= 38.0 °C | RR > 24 rpm\n"
        f"Min signal quality: {MIN_SIGNAL_QUALITY:.2f} | Persistence: 2 readings"
    )

readings_resp = call_api_or_none("GET", "/api/readings?limit=120")
alerts_resp = call_api_or_none("GET", "/api/alerts?limit=50")

readings = readings_resp["items"] if readings_resp else get_recent_readings(limit=120)
alerts = alerts_resp["items"] if alerts_resp else get_recent_alerts(limit=50)
if readings_resp is None or alerts_resp is None:
    st.warning("The API did not respond. Showing the local database.")

if not readings:
    st.info(
        "No wearable readings stored yet. Use the sidebar buttons or the Vertical Pipeline "
        f"Demo ({API_BASE_URL}/) to send simulated readings."
    )
    st.stop()

df = pd.DataFrame(readings)
df["time_utc"] = pd.to_datetime(df["timestamp"], utc=True, format="mixed")
latest = df.iloc[-1]
st.caption(f"Latest reading #{latest['id']}  |  {latest['time_utc']:%Y-%m-%d %H:%M:%S} UTC")
if not latest["quality_ok"]:
    st.warning("Low signal. This packet was saved, but no alert was raised.")
elif alerts and alerts[0]["reading_id"] == latest["id"]:
    st.error(f"Alert for review: {alerts[0]['reason']}")
elif latest["is_abnormal"]:
    st.info("Watch: one unusual reading. Waiting for confirmation.")

c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric("Heart Rate", f"{latest['heart_rate']:.1f} bpm" if pd.notna(latest["heart_rate"]) else "MISSING")
c2.metric("SpO2", f"{latest['spo2']:.1f} %" if pd.notna(latest["spo2"]) else "MISSING")
c3.metric("Temperature", f"{latest['temperature']:.2f} °C" if pd.notna(latest["temperature"]) else "MISSING")
c4.metric("Resp. Rate", f"{latest['respiratory_rate']:.1f} rpm" if pd.notna(latest["respiratory_rate"]) else "MISSING")
c5.metric(
    "Signal Quality",
    f"{latest['signal_quality']:.2f}",
    "OK" if latest["quality_ok"] else "Low quality",
    delta_color="normal" if latest["quality_ok"] else "inverse",
)
c6.metric(
    "Anomaly Score",
    f"{latest['anomaly_score']:.3f}",
    "Not used" if not latest["quality_ok"] else ("Abnormal" if latest["is_abnormal"] else "Normal"),
    delta_color="off",
)

st.subheader("Vital signs over time")
fig = make_subplots(
    rows=2,
    cols=2,
    subplot_titles=("Heart Rate (bpm)", "SpO2 (%)", "Body Temperature (°C)", "Respiratory Rate (rpm)"),
    vertical_spacing=0.14,
)

plots = [
    ("heart_rate", 1, 1, "#0284c7", SAFETY_LIMITS["heart_rate"]["max"]),
    ("spo2", 1, 2, "#0f766e", SAFETY_LIMITS["spo2"]["min"]),
    ("temperature", 2, 1, "#d97706", SAFETY_LIMITS["temperature"]["max"]),
    ("respiratory_rate", 2, 2, "#7c3aed", SAFETY_LIMITS["respiratory_rate"]["max"]),
]

for col_name, r_idx, c_idx, color, threshold in plots:
    fig.add_trace(
        go.Scatter(
            x=df["time_utc"],
            y=df[col_name],
            mode="lines+markers",
            name=col_name,
            line=dict(color=color, width=2),
        ),
        row=r_idx,
        col=c_idx,
    )
    fig.add_hline(
        y=threshold,
        line_dash="dash",
        line_color="#dc2626",
        row=r_idx,
        col=c_idx,
    )

fig.update_layout(height=470, showlegend=False, margin=dict(l=20, r=20, t=40, b=20))
st.plotly_chart(fig, use_container_width=True)

col_left, col_right = st.columns([1.15, 1])

with col_left:
    st.subheader("Isolation Forest Anomaly Score")
    score_fig = go.Figure()
    score_fig.add_trace(
        go.Scatter(
            x=df["time_utc"],
            y=df["anomaly_score"],
            mode="lines+markers",
            name="Anomaly Score",
            line=dict(color="#dc2626", width=2),
        )
    )
    score_fig.add_hline(y=0.0, line_dash="dash", line_color="#64748b", annotation_text="Anomaly threshold (0.0)")
    score_fig.update_layout(
        height=310,
        xaxis_title="Time (UTC)",
        yaxis_title="Score (higher = more unusual)",
        margin=dict(l=20, r=20, t=20, b=20),
    )
    st.plotly_chart(score_fig, use_container_width=True)

with col_right:
    st.subheader(f"Alert Timeline ({len(alerts)} alerts)")
    if alerts:
        alerts_df = pd.DataFrame(alerts)[
            ["id", "reading_id", "severity", "anomaly_score", "signal_quality", "reason"]
        ]
        st.dataframe(alerts_df, use_container_width=True, height=295, hide_index=True)
    else:
        st.success("No alerts triggered so far.")

st.subheader("HL7 FHIR R4 Export Inspector")
selected_id = st.selectbox(
    "Select stored reading ID to inspect FHIR R4 JSON",
    options=df["id"].tolist()[::-1],
)
selected_row = next(row for row in readings if row["id"] == selected_id)
fhir_device = build_fhir_device(
    selected_row["device_id"],
    selected_row["patient_id"],
    selected_row["battery_level"],
)
fhir_obs = build_fhir_observations(selected_row)

tab_names = ["Device"] + list(fhir_obs.keys())
tabs = st.tabs(tab_names)
with tabs[0]:
    st.json(fhir_device)
for tab, key in zip(tabs[1:], fhir_obs.keys()):
    with tab:
        st.json(fhir_obs[key])

bundle_preview = {
    "resourceType": "Bundle",
    "type": "collection",
    "entry": [{"resource": fhir_device}] + [{"resource": v} for v in fhir_obs.values()],
}
st.download_button(
    label=f"Download FHIR R4 Bundle JSON (Reading #{selected_id})",
    data=json.dumps(bundle_preview, indent=2),
    file_name=f"fhir-reading-{selected_id}.json",
    mime="application/json",
)
