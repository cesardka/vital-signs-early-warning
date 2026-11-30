from typing import Any

import numpy as np
import pandas as pd

from app.config import WINDOW_SIZE
from app.schemas import WindowStats

VITAL_COLUMNS = ("heart_rate", "spo2", "temperature", "respiratory_rate")

BASELINE_FALLBACKS = {
    "heart_rate": 73.0,
    "spo2": 97.6,
    "temperature": 36.6,
    "respiratory_rate": 15.2,
}

FEATURE_ORDER = [
    f"{col}_{stat}"
    for col in VITAL_COLUMNS
    for stat in ("latest", "mean", "std", "delta")
] + ["missing_rate"]


def compute_window_stats(
    recent_readings: list[dict[str, Any]],
    window_size: int = WINDOW_SIZE,
) -> tuple[WindowStats, np.ndarray]:
    good_rows = [r for r in recent_readings if r.get("quality_ok", True)]
    window_rows = (good_rows or recent_readings)[-window_size:]
    df = pd.DataFrame(window_rows)

    for col in VITAL_COLUMNS:
        if col not in df.columns:
            df[col] = np.nan
        df[col] = pd.to_numeric(df[col], errors="coerce")

    total_cells = len(df) * len(VITAL_COLUMNS)
    missing_cells = int(df[list(VITAL_COLUMNS)].isna().sum().sum()) if total_cells else 0
    missing_rate = round(missing_cells / total_cells, 3) if total_cells else 0.0

    features: dict[str, float] = {}
    for col in VITAL_COLUMNS:
        valid = df[col].dropna()
        if valid.empty:
            fallback = BASELINE_FALLBACKS[col]
            latest, mean, std, delta = fallback, fallback, 0.0, 0.0
        else:
            latest = float(valid.iloc[-1])
            mean = float(valid.mean())
            std = float(valid.std(ddof=0)) if len(valid) > 1 else 0.0
            delta = float(valid.iloc[-1] - valid.iloc[0]) if len(valid) > 1 else 0.0

        features[f"{col}_latest"] = round(latest, 3)
        features[f"{col}_mean"] = round(mean, 3)
        features[f"{col}_std"] = round(std, 3)
        features[f"{col}_delta"] = round(delta, 3)

    features["missing_rate"] = missing_rate

    vector = np.array([[features[name] for name in FEATURE_ORDER]], dtype=float)
    stats = WindowStats(
        window_size=window_size,
        readings_in_window=len(window_rows),
        missing_rate=missing_rate,
        features=features,
    )
    return stats, vector
