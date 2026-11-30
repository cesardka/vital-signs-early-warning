import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from app.config import get_db_path


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[Path] = None) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                heart_rate REAL,
                spo2 REAL,
                temperature REAL,
                respiratory_rate REAL,
                battery_level REAL NOT NULL,
                signal_quality REAL NOT NULL,
                scenario_label TEXT NOT NULL,
                quality_ok INTEGER NOT NULL,
                anomaly_score REAL NOT NULL DEFAULT 0.0,
                is_abnormal INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reading_id INTEGER NOT NULL,
                patient_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                severity TEXT NOT NULL,
                anomaly_score REAL NOT NULL,
                signal_quality REAL NOT NULL,
                reason TEXT NOT NULL,
                triggers_json TEXT NOT NULL,
                FOREIGN KEY (reading_id) REFERENCES readings(id)
            )
            """
        )
        conn.commit()


def insert_reading(data: dict[str, Any], db_path: Optional[Path] = None) -> int:
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO readings (
                patient_id, device_id, timestamp,
                heart_rate, spo2, temperature, respiratory_rate,
                battery_level, signal_quality, scenario_label,
                quality_ok, anomaly_score, is_abnormal
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["patient_id"],
                data["device_id"],
                data["timestamp"],
                data.get("heart_rate"),
                data.get("spo2"),
                data.get("temperature"),
                data.get("respiratory_rate"),
                data["battery_level"],
                data["signal_quality"],
                data["scenario_label"],
                int(data["quality_ok"]),
                float(data.get("anomaly_score", 0.0)),
                int(data.get("is_abnormal", False)),
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)


def update_reading_analysis(
    reading_id: int,
    anomaly_score: float,
    is_abnormal: bool,
    db_path: Optional[Path] = None,
) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE readings SET anomaly_score = ?, is_abnormal = ? WHERE id = ?",
            (float(anomaly_score), int(is_abnormal), reading_id),
        )
        conn.commit()


def insert_alert(data: dict[str, Any], db_path: Optional[Path] = None) -> int:
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO alerts (
                reading_id, patient_id, device_id, timestamp,
                severity, anomaly_score, signal_quality, reason, triggers_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["reading_id"],
                data["patient_id"],
                data["device_id"],
                data["timestamp"],
                data["severity"],
                float(data["anomaly_score"]),
                float(data["signal_quality"]),
                data["reason"],
                json.dumps(data["triggers"]),
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_recent_readings(
    limit: int = 100,
    patient_id: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        if patient_id:
            rows = conn.execute(
                "SELECT * FROM readings WHERE patient_id = ? ORDER BY id DESC LIMIT ?",
                (patient_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM readings ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    result = []
    for row in reversed(rows):
        item = dict(row)
        item["quality_ok"] = bool(item["quality_ok"])
        item["is_abnormal"] = bool(item["is_abnormal"])
        result.append(item)
    return result


def get_reading_by_id(
    reading_id: int,
    db_path: Optional[Path] = None,
) -> Optional[dict[str, Any]]:
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM readings WHERE id = ?",
            (reading_id,),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["quality_ok"] = bool(item["quality_ok"])
    item["is_abnormal"] = bool(item["is_abnormal"])
    return item


def get_recent_alerts(
    limit: int = 50,
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM alerts ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["triggers"] = json.loads(item.pop("triggers_json"))
        result.append(item)
    return result


def get_counts(db_path: Optional[Path] = None) -> dict[str, int]:
    with _connect(db_path) as conn:
        readings_count = conn.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
        alerts_count = conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
    return {"readings": int(readings_count), "alerts": int(alerts_count)}


def clear_all_data(db_path: Optional[Path] = None) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM alerts")
        conn.execute("DELETE FROM readings")
        conn.commit()
