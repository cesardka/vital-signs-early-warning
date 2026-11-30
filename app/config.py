import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "vitals.db"


def get_db_path() -> Path:
    return Path(os.getenv("VITAL_DB_PATH", str(DEFAULT_DB_PATH)))


DEFAULT_PATIENT_ID = "patient-sim-001"
DEFAULT_DEVICE_ID = "wearable-wrist-01"
SAMPLING_INTERVAL_SECONDS = 5
WINDOW_SIZE = 6

MIN_SIGNAL_QUALITY = 0.70
PERSISTENCE_REQUIRED = 2

SAFETY_LIMITS = {
    "heart_rate": {"min": 45.0, "max": 110.0, "label": "Heart rate", "unit": "bpm"},
    "spo2": {"min": 92.0, "max": 100.0, "label": "SpO2", "unit": "%"},
    "temperature": {"min": 35.5, "max": 38.0, "label": "Body temperature", "unit": "°C"},
    "respiratory_rate": {"min": 10.0, "max": 24.0, "label": "Respiratory rate", "unit": "rpm"},
}

LOINC_CODES = {
    "heart_rate": {
        "code": "8867-4",
        "display": "Heart rate",
        "unit": "beats/minute",
        "ucum": "/min",
    },
    "spo2": {
        "code": "59408-5",
        "display": "Oxygen saturation in Arterial blood by Pulse oximetry",
        "unit": "%",
        "ucum": "%",
    },
    "temperature": {
        "code": "8310-5",
        "display": "Body temperature",
        "unit": "Cel",
        "ucum": "Cel",
    },
    "respiratory_rate": {
        "code": "9279-1",
        "display": "Respiratory rate",
        "unit": "breaths/minute",
        "ucum": "/min",
    },
}

CLINICAL_DISCLAIMER = (
    "Prototype for academic demonstration only. Uses synthetic data, does not "
    "diagnose or recommend treatment, and requires human clinical review."
)
