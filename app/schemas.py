from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.config import DEFAULT_DEVICE_ID, DEFAULT_PATIENT_ID


class WearableReadingIn(BaseModel):
    patient_id: str = Field(default=DEFAULT_PATIENT_ID, min_length=1, max_length=64)
    device_id: str = Field(default=DEFAULT_DEVICE_ID, min_length=1, max_length=64)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    heart_rate: Optional[float] = Field(default=None, ge=25.0, le=240.0)
    spo2: Optional[float] = Field(default=None, ge=50.0, le=100.0)
    temperature: Optional[float] = Field(default=None, ge=32.0, le=43.0)
    respiratory_rate: Optional[float] = Field(default=None, ge=4.0, le=60.0)
    battery_level: float = Field(default=85.0, ge=0.0, le=100.0)
    signal_quality: float = Field(default=0.95, ge=0.0, le=1.0)
    scenario_label: str = Field(default="normal", max_length=64)


class ReadingRecord(WearableReadingIn):
    id: int
    quality_ok: bool
    anomaly_score: float
    is_abnormal: bool


class WindowStats(BaseModel):
    window_size: int
    readings_in_window: int
    missing_rate: float
    features: dict[str, float]


class AlertDecision(BaseModel):
    anomaly_score: float
    model_flagged: bool
    safety_triggers: list[str]
    quality_ok: bool
    consecutive_abnormal: int
    alert_triggered: bool
    severity: str
    reason: str
    disclaimer: str


class AlertRecord(BaseModel):
    id: int
    reading_id: int
    patient_id: str
    device_id: str
    timestamp: str
    severity: str
    anomaly_score: float
    signal_quality: float
    reason: str
    triggers: list[str]


class PipelineResult(BaseModel):
    reading: ReadingRecord
    window: WindowStats
    decision: AlertDecision
    alert: Optional[AlertRecord] = None
    fhir_device: dict[str, Any]
    fhir_observations: dict[str, dict[str, Any]]
