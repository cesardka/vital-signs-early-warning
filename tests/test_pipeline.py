from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import get_counts, init_db
from app.main import app
from app.pipeline import process_reading
from app.schemas import WearableReadingIn
from app.simulator import WearableSimulator


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_file = tmp_path / "test_vitals.db"
    monkeypatch.setenv("VITAL_DB_PATH", str(db_file))
    init_db(db_file)
    return db_file


def test_normal_readings_produce_no_alert(temp_db: Path) -> None:
    sim = WearableSimulator(seed=7)
    for _ in range(8):
        res = process_reading(sim.next_reading(scenario="normal"), db_path=temp_db)
        assert res.decision.alert_triggered is False
    counts = get_counts(temp_db)
    assert counts["readings"] == 8
    assert counts["alerts"] == 0


def test_low_spo2_tachycardia_requires_persistence_and_triggers_alert(temp_db: Path) -> None:
    for _ in range(6):
        normal = WearableReadingIn(
            heart_rate=73.0,
            spo2=97.6,
            temperature=36.6,
            respiratory_rate=15.0,
            signal_quality=0.96,
            scenario_label="normal",
        )
        process_reading(normal, db_path=temp_db)

    first_event = WearableReadingIn(
        heart_rate=122.0,
        spo2=88.5,
        temperature=37.4,
        respiratory_rate=26.0,
        signal_quality=0.95,
        scenario_label="low_spo2_tachycardia",
    )
    res1 = process_reading(first_event, db_path=temp_db)
    assert res1.decision.alert_triggered is False
    assert res1.decision.severity == "watch"
    assert res1.decision.consecutive_abnormal == 1

    second_event = WearableReadingIn(
        heart_rate=125.0,
        spo2=87.8,
        temperature=37.5,
        respiratory_rate=27.0,
        signal_quality=0.96,
        scenario_label="low_spo2_tachycardia",
    )
    res2 = process_reading(second_event, db_path=temp_db)
    assert res2.decision.alert_triggered is True
    assert res2.decision.severity == "high"
    assert res2.alert is not None
    assert "SpO2" in res2.decision.reason
    assert get_counts(temp_db)["alerts"] == 1


def test_bad_signal_quality_suppresses_false_alert(temp_db: Path) -> None:
    for _ in range(3):
        noisy = WearableReadingIn(
            heart_rate=150.0,
            spo2=83.0,
            temperature=39.2,
            respiratory_rate=32.0,
            signal_quality=0.40,
            scenario_label="bad_signal",
        )
        res = process_reading(noisy, db_path=temp_db)
        assert res.reading.quality_ok is False
        assert res.decision.alert_triggered is False
        assert res.decision.severity == "suppressed"

    counts = get_counts(temp_db)
    assert counts["readings"] == 3
    assert counts["alerts"] == 0


def test_missing_packets_computed_without_error(temp_db: Path) -> None:
    reading = WearableReadingIn(
        heart_rate=74.0,
        spo2=None,
        temperature=36.7,
        respiratory_rate=15.0,
        signal_quality=0.85,
        scenario_label="missing_packets",
    )
    res = process_reading(reading, db_path=temp_db)
    assert res.window.missing_rate > 0.0
    assert "spo2" not in res.fhir_observations
    assert "heart_rate" in res.fhir_observations


def test_fhir_r4_observations_and_device_mapping(temp_db: Path) -> None:
    reading = WearableReadingIn(
        heart_rate=78.0,
        spo2=97.0,
        temperature=36.8,
        respiratory_rate=16.0,
        battery_level=88.0,
        signal_quality=0.95,
    )
    res = process_reading(reading, db_path=temp_db)

    assert res.fhir_device["resourceType"] == "Device"
    assert res.fhir_device["patient"]["reference"] == "Patient/patient-sim-001"

    expected_loinc = {
        "heart_rate": ("8867-4", "/min"),
        "spo2": ("59408-5", "%"),
        "temperature": ("8310-5", "Cel"),
        "respiratory_rate": ("9279-1", "/min"),
    }
    for field, (loinc, ucum) in expected_loinc.items():
        obs = res.fhir_observations[field]
        assert obs["resourceType"] == "Observation"
        assert obs["code"]["coding"][0]["code"] == loinc
        assert obs["valueQuantity"]["code"] == ucum
        assert obs["device"]["reference"] == "Device/wearable-wrist-01"


def test_fastapi_endpoints_and_pydantic_422(temp_db: Path) -> None:
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "Wrist Wearable Simulator" in page.text

        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        valid = client.post(
            "/api/readings",
            json={
                "heart_rate": 75.0,
                "spo2": 98.0,
                "temperature": 36.6,
                "respiratory_rate": 15.0,
                "signal_quality": 0.94,
            },
        )
        assert valid.status_code == 201
        assert valid.json()["reading"]["id"] == 1

        invalid = client.post(
            "/api/readings",
            json={
                "heart_rate": 500.0,
                "spo2": 140.0,
                "temperature": 55.0,
                "respiratory_rate": 99.0,
            },
        )
        assert invalid.status_code == 422

        fhir_resp = client.get("/api/fhir/latest")
        assert fhir_resp.status_code == 200
        assert fhir_resp.json()["device"]["resourceType"] == "Device"

        step_resp = client.post("/api/simulate/step?scenario=normal")
        assert step_resp.status_code == 200
        assert step_resp.json()["counts"]["readings"] == 2
