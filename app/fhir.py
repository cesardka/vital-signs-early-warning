from typing import Any

from app.config import CLINICAL_DISCLAIMER, LOINC_CODES


def build_fhir_device(
    device_id: str,
    patient_id: str,
    battery_level: float,
) -> dict[str, Any]:
    return {
        "resourceType": "Device",
        "id": device_id,
        "status": "active",
        "manufacturer": "Academic Simulator (Python)",
        "deviceName": [
            {
                "name": "Simulated Wrist Vital-Signs Wearable",
                "type": "user-friendly-name",
            }
        ],
        "type": {
            "text": "Simulated multi-parameter wrist wearable (HR, SpO2, Temp, RR)"
        },
        "patient": {"reference": f"Patient/{patient_id}"},
        "property": [
            {
                "type": {"text": "battery-level"},
                "valueQuantity": [
                    {
                        "value": round(float(battery_level), 1),
                        "unit": "%",
                        "system": "http://unitsofmeasure.org",
                        "code": "%",
                    }
                ],
            }
        ],
        "note": [{"text": CLINICAL_DISCLAIMER}],
    }


def build_fhir_observations(reading: dict[str, Any]) -> dict[str, dict[str, Any]]:
    observations: dict[str, dict[str, Any]] = {}
    reading_id = reading.get("id", "draft")
    patient_id = reading["patient_id"]
    device_id = reading["device_id"]
    timestamp = reading["timestamp"]
    signal_quality = reading["signal_quality"]

    for field, meta in LOINC_CODES.items():
        value = reading.get(field)
        if value is None:
            continue
        observations[field] = {
            "resourceType": "Observation",
            "id": f"obs-{reading_id}-{field.replace('_', '-')}",
            "status": "final",
            "category": [
                {
                    "coding": [
                        {
                            "system": "http://terminology.hl7.org/CodeSystem/observation-category",
                            "code": "vital-signs",
                            "display": "Vital Signs",
                        }
                    ]
                }
            ],
            "code": {
                "coding": [
                    {
                        "system": "http://loinc.org",
                        "code": meta["code"],
                        "display": meta["display"],
                    }
                ],
                "text": meta["display"],
            },
            "subject": {"reference": f"Patient/{patient_id}"},
            "device": {"reference": f"Device/{device_id}"},
            "effectiveDateTime": timestamp,
            "valueQuantity": {
                "value": value,
                "unit": meta["unit"],
                "system": "http://unitsofmeasure.org",
                "code": meta["ucum"],
            },
            "note": [
                {
                    "text": (
                        f"Signal quality: {signal_quality:.2f}. "
                        f"Anomaly score: {reading.get('anomaly_score', 0.0):.3f}. "
                        f"{CLINICAL_DISCLAIMER}"
                    )
                }
            ],
        }
    return observations
