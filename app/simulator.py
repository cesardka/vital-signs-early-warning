import argparse
import random
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests

from app.config import (
    DEFAULT_DEVICE_ID,
    DEFAULT_PATIENT_ID,
    SAMPLING_INTERVAL_SECONDS,
)
from app.schemas import WearableReadingIn

SCENARIOS = (
    "normal",
    "low_spo2_tachycardia",
    "fever",
    "subtle_drift",
    "bad_signal",
    "missing_packets",
)


class WearableSimulator:
    def __init__(
        self,
        patient_id: str = DEFAULT_PATIENT_ID,
        device_id: str = DEFAULT_DEVICE_ID,
        seed: int = 42,
    ) -> None:
        self.patient_id = patient_id
        self.device_id = device_id
        self.rng = random.Random(seed)
        self.scenario = "normal"
        self.scenario_step = 0
        self.battery_level = 96.0

    def set_scenario(self, scenario: str) -> None:
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scenario '{scenario}'. Valid: {SCENARIOS}")
        self.scenario = scenario
        self.scenario_step = 0

    def next_reading(
        self,
        scenario: Optional[str] = None,
        timestamp: Optional[datetime] = None,
    ) -> WearableReadingIn:
        active = scenario or self.scenario
        if scenario and scenario != self.scenario:
            self.set_scenario(scenario)

        step = self.scenario_step
        self.scenario_step += 1
        self.battery_level = max(15.0, round(self.battery_level - 0.05, 2))
        ts = timestamp or datetime.now(timezone.utc)

        hr = self.rng.gauss(73.0, 3.2)
        spo2 = self.rng.gauss(97.6, 0.5)
        temp = self.rng.gauss(36.6, 0.14)
        rr = self.rng.gauss(15.2, 1.0)
        quality = self.rng.uniform(0.90, 0.99)

        if active == "low_spo2_tachycardia":
            ramp = min(1.0, (step + 1) / 3.0)
            spo2 = self.rng.gauss(94.5 - 6.0 * ramp, 0.5)
            hr = self.rng.gauss(96.0 + 26.0 * ramp, 3.0)
            rr = self.rng.gauss(20.0 + 6.5 * ramp, 1.0)
            temp = self.rng.gauss(37.2, 0.15)
        elif active == "fever":
            ramp = min(1.0, (step + 1) / 2.0)
            temp = self.rng.gauss(37.6 + 1.3 * ramp, 0.15)
            hr = self.rng.gauss(92.0 + 16.0 * ramp, 3.0)
            rr = self.rng.gauss(19.0 + 3.0 * ramp, 0.9)
            spo2 = self.rng.gauss(96.0, 0.5)
        elif active == "subtle_drift":
            ramp = min(1.0, (step + 1) / 3.0)
            hr = self.rng.gauss(86.0 + 18.0 * ramp, 2.0)
            spo2 = self.rng.gauss(95.5 - 2.8 * ramp, 0.3)
            temp = self.rng.gauss(37.1 + 0.65 * ramp, 0.1)
            rr = self.rng.gauss(18.5 + 4.0 * ramp, 0.7)
        elif active == "bad_signal":
            quality = self.rng.uniform(0.28, 0.55)
            hr = self.rng.uniform(128.0, 158.0)
            spo2 = self.rng.uniform(82.0, 88.0)
            temp = self.rng.uniform(35.0, 39.2)
            rr = self.rng.uniform(25.0, 34.0)
        elif active == "missing_packets":
            quality = self.rng.uniform(0.75, 0.88)

        hr_val: Optional[float] = round(max(35.0, min(200.0, hr)), 1)
        spo2_val: Optional[float] = round(max(70.0, min(100.0, spo2)), 1)
        temp_val: Optional[float] = round(max(34.0, min(41.5, temp)), 2)
        rr_val: Optional[float] = round(max(6.0, min(45.0, rr)), 1)

        if active == "missing_packets":
            drop_field = self.rng.choice(["heart_rate", "spo2", "temperature", "respiratory_rate"])
            if drop_field == "heart_rate":
                hr_val = None
            elif drop_field == "spo2":
                spo2_val = None
            elif drop_field == "temperature":
                temp_val = None
            else:
                rr_val = None

        return WearableReadingIn(
            patient_id=self.patient_id,
            device_id=self.device_id,
            timestamp=ts,
            heart_rate=hr_val,
            spo2=spo2_val,
            temperature=temp_val,
            respiratory_rate=rr_val,
            battery_level=self.battery_level,
            signal_quality=round(quality, 2),
            scenario_label=active,
        )


def generate_stream(
    schedule: list[tuple[str, int]],
    seed: int = 42,
    start_time: Optional[datetime] = None,
) -> list[WearableReadingIn]:
    sim = WearableSimulator(seed=seed)
    ts = start_time or datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone.utc)
    readings: list[WearableReadingIn] = []
    for scenario, count in schedule:
        sim.set_scenario(scenario)
        for _ in range(count):
            readings.append(sim.next_reading(timestamp=ts))
            ts += timedelta(seconds=SAMPLING_INTERVAL_SECONDS)
    return readings


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulated wrist wearable HTTP sender.")
    parser.add_argument("--api", default="http://localhost:8000", help="FastAPI base URL")
    parser.add_argument("--scenario", default="normal", choices=SCENARIOS)
    parser.add_argument("--interval", type=float, default=float(SAMPLING_INTERVAL_SECONDS))
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    sim = WearableSimulator(seed=args.seed)
    sim.set_scenario(args.scenario)
    endpoint = f"{args.api.rstrip('/')}/api/readings"

    for idx in range(args.count):
        reading = sim.next_reading()
        response = requests.post(endpoint, json=reading.model_dump(mode="json"), timeout=5)
        response.raise_for_status()
        body = response.json()
        decision = body["decision"]
        print(
            f"[{idx + 1}/{args.count}] scenario={reading.scenario_label} "
            f"HR={reading.heart_rate} SpO2={reading.spo2} T={reading.temperature} "
            f"RR={reading.respiratory_rate} Q={reading.signal_quality} -> "
            f"score={decision['anomaly_score']:.3f} alert={decision['alert_triggered']}"
        )
        if idx < args.count - 1:
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
