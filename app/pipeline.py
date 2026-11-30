from pathlib import Path
from typing import Optional

from app.config import MIN_SIGNAL_QUALITY, WINDOW_SIZE
from app.database import (
    get_recent_readings,
    init_db,
    insert_alert,
    insert_reading,
    update_reading_analysis,
)
from app.fhir import build_fhir_device, build_fhir_observations
from app.model import EarlyWarningDetector, get_detector
from app.processing import compute_window_stats
from app.schemas import AlertRecord, PipelineResult, ReadingRecord, WearableReadingIn


def process_reading(
    payload: WearableReadingIn,
    db_path: Optional[Path] = None,
    detector: Optional[EarlyWarningDetector] = None,
) -> PipelineResult:
    init_db(db_path)
    active_detector = detector or get_detector()

    previous_readings = get_recent_readings(
        limit=WINDOW_SIZE * 3,
        patient_id=payload.patient_id,
        db_path=db_path,
    )

    quality_ok = payload.signal_quality >= MIN_SIGNAL_QUALITY
    record_data = payload.model_dump()
    record_data["timestamp"] = payload.timestamp.isoformat()
    record_data["quality_ok"] = quality_ok

    reading_id = insert_reading(record_data, db_path=db_path)
    record_data["id"] = reading_id

    window_input = previous_readings + [record_data]
    window_stats, feature_vector = compute_window_stats(window_input, window_size=WINDOW_SIZE)

    decision, is_abnormal = active_detector.evaluate(
        current_reading=record_data,
        feature_vector=feature_vector,
        previous_readings=previous_readings,
    )

    update_reading_analysis(
        reading_id=reading_id,
        anomaly_score=decision.anomaly_score,
        is_abnormal=is_abnormal,
        db_path=db_path,
    )
    record_data["anomaly_score"] = decision.anomaly_score
    record_data["is_abnormal"] = is_abnormal

    alert_record: Optional[AlertRecord] = None
    if decision.alert_triggered:
        triggers = list(decision.safety_triggers)
        if decision.model_flagged:
            triggers.append(f"IsolationForest(score={decision.anomaly_score:.3f})")
        alert_payload = {
            "reading_id": reading_id,
            "patient_id": payload.patient_id,
            "device_id": payload.device_id,
            "timestamp": record_data["timestamp"],
            "severity": decision.severity,
            "anomaly_score": decision.anomaly_score,
            "signal_quality": payload.signal_quality,
            "reason": decision.reason,
            "triggers": triggers,
        }
        alert_id = insert_alert(alert_payload, db_path=db_path)
        alert_record = AlertRecord(id=alert_id, **alert_payload)

    fhir_device = build_fhir_device(
        device_id=payload.device_id,
        patient_id=payload.patient_id,
        battery_level=payload.battery_level,
    )
    fhir_observations = build_fhir_observations(record_data)

    return PipelineResult(
        reading=ReadingRecord(**record_data),
        window=window_stats,
        decision=decision,
        alert=alert_record,
        fhir_device=fhir_device,
        fhir_observations=fhir_observations,
    )
