from typing import Any

import numpy as np
from sklearn.ensemble import IsolationForest

from app.config import (
    CLINICAL_DISCLAIMER,
    MIN_SIGNAL_QUALITY,
    PERSISTENCE_REQUIRED,
    SAFETY_LIMITS,
    WINDOW_SIZE,
)
from app.processing import compute_window_stats
from app.schemas import AlertDecision
from app.simulator import generate_stream


class EarlyWarningDetector:
    def __init__(self, random_state: int = 42, baseline_samples: int = 600) -> None:
        self.random_state = random_state
        self.model = IsolationForest(
            n_estimators=150,
            contamination=0.01,
            random_state=random_state,
        )
        self._train_on_normal_baseline(baseline_samples)

    def _train_on_normal_baseline(self, baseline_samples: int) -> None:
        stream = generate_stream([("normal", baseline_samples)], seed=1001)
        rows = [r.model_dump() for r in stream]
        vectors: list[np.ndarray] = []
        for idx in range(len(rows)):
            start = max(0, idx - WINDOW_SIZE + 1)
            _, vec = compute_window_stats(rows[start : idx + 1])
            vectors.append(vec[0])
        train_matrix = np.vstack(vectors)
        self.model.fit(train_matrix)

    def score_window(self, feature_vector: np.ndarray) -> tuple[float, bool]:
        raw_decision = float(self.model.decision_function(feature_vector)[0])
        anomaly_score = round(-raw_decision, 4)
        model_flagged = bool(self.model.predict(feature_vector)[0] == -1)
        return anomaly_score, model_flagged

    @staticmethod
    def check_safety_rules(reading: dict[str, Any]) -> list[str]:
        triggers: list[str] = []
        for field, bounds in SAFETY_LIMITS.items():
            value = reading.get(field)
            if value is None:
                continue
            if value < bounds["min"]:
                triggers.append(
                    f"Low {bounds['label']} ({value} {bounds['unit']} < {bounds['min']})"
                )
            elif value >= bounds["max"] if field == "temperature" else value > bounds["max"]:
                op = ">=" if field == "temperature" else ">"
                triggers.append(
                    f"High {bounds['label']} ({value} {bounds['unit']} {op} {bounds['max']})"
                )
        return triggers

    def evaluate(
        self,
        current_reading: dict[str, Any],
        feature_vector: np.ndarray,
        previous_readings: list[dict[str, Any]],
    ) -> tuple[AlertDecision, bool]:
        signal_quality = float(current_reading["signal_quality"])
        quality_ok = signal_quality >= MIN_SIGNAL_QUALITY
        anomaly_score, model_flagged = self.score_window(feature_vector)

        if not quality_ok:
            decision = AlertDecision(
                anomaly_score=anomaly_score,
                model_flagged=False,
                safety_triggers=[],
                quality_ok=False,
                consecutive_abnormal=0,
                alert_triggered=False,
                severity="suppressed",
                reason=(
                    f"Low signal quality ({signal_quality:.2f} < {MIN_SIGNAL_QUALITY:.2f}). "
                    "Alert suppressed to prevent false alarm; check wearable fit."
                ),
                disclaimer=CLINICAL_DISCLAIMER,
            )
            return decision, False

        safety_triggers = self.check_safety_rules(current_reading)
        is_abnormal = bool(safety_triggers) or model_flagged

        consecutive = 0
        if is_abnormal:
            consecutive = 1
            for prev in reversed(previous_readings):
                if not prev.get("quality_ok", True):
                    continue
                if prev.get("is_abnormal", False):
                    consecutive += 1
                else:
                    break

        alert_triggered = is_abnormal and consecutive >= PERSISTENCE_REQUIRED

        if alert_triggered:
            if len(safety_triggers) >= 2 or (
                current_reading.get("spo2") is not None and current_reading["spo2"] < 90.0
            ):
                severity = "high"
            else:
                severity = "medium"

            parts = list(safety_triggers)
            if model_flagged:
                parts.append(f"Isolation Forest anomaly (score={anomaly_score:.3f})")
            reason = (
                f"{'; '.join(parts)} — confirmed across {consecutive} consecutive readings."
            )
        elif is_abnormal:
            severity = "watch"
            parts = list(safety_triggers)
            if model_flagged:
                parts.append(f"Isolation Forest anomaly (score={anomaly_score:.3f})")
            reason = (
                f"Single abnormal reading ({'; '.join(parts)}). "
                f"Waiting for {PERSISTENCE_REQUIRED} consecutive readings before alerting."
            )
        else:
            severity = "normal"
            reason = "Vital signs are within normal baseline and safety limits."

        decision = AlertDecision(
            anomaly_score=anomaly_score,
            model_flagged=model_flagged,
            safety_triggers=safety_triggers,
            quality_ok=True,
            consecutive_abnormal=consecutive,
            alert_triggered=alert_triggered,
            severity=severity,
            reason=reason,
            disclaimer=CLINICAL_DISCLAIMER,
        )
        return decision, is_abnormal


_DETECTOR_INSTANCE: EarlyWarningDetector | None = None


def get_detector() -> EarlyWarningDetector:
    global _DETECTOR_INSTANCE
    if _DETECTOR_INSTANCE is None:
        _DETECTOR_INSTANCE = EarlyWarningDetector()
    return _DETECTOR_INSTANCE
