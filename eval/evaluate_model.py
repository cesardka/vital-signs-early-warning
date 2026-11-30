import json
import sys
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import MIN_SIGNAL_QUALITY, PERSISTENCE_REQUIRED, SAMPLING_INTERVAL_SECONDS, WINDOW_SIZE
from app.model import EarlyWarningDetector
from app.processing import compute_window_stats
from app.simulator import generate_stream

CLINICAL_EVENT_SCENARIOS = {"low_spo2_tachycardia", "fever", "subtle_drift"}

TEST_SCHEDULE = [
    ("normal", 30),
    ("low_spo2_tachycardia", 12),
    ("normal", 25),
    ("bad_signal", 10),
    ("normal", 25),
    ("fever", 12),
    ("normal", 25),
    ("missing_packets", 10),
    ("normal", 25),
    ("subtle_drift", 12),
    ("normal", 24),
]

TEST_SEEDS = [201, 202, 203, 204, 205]


def run_mode(
    detector: EarlyWarningDetector,
    stream: list[dict[str, Any]],
    mode: str,
) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = []
    outputs: list[dict[str, Any]] = []

    for row in stream:
        window_input = history + [row]
        _, vec = compute_window_stats(window_input, window_size=WINDOW_SIZE)
        score, model_flagged = detector.score_window(vec)
        safety_triggers = detector.check_safety_rules(row)
        quality_ok = row["signal_quality"] >= MIN_SIGNAL_QUALITY

        if mode == "hybrid_ungated":
            is_abnormal = bool(safety_triggers) or model_flagged
            alert = is_abnormal
            stored_quality_ok = True
        else:
            stored_quality_ok = quality_ok
            if not quality_ok:
                is_abnormal = False
                alert = False
            else:
                if mode == "rules_only":
                    is_abnormal = bool(safety_triggers)
                elif mode == "iforest_only":
                    is_abnormal = model_flagged
                elif mode == "hybrid_gated":
                    is_abnormal = bool(safety_triggers) or model_flagged
                else:
                    raise ValueError(f"Unknown mode: {mode}")

                consecutive = 0
                if is_abnormal:
                    consecutive = 1
                    for prev in reversed(history):
                        if not prev["quality_ok"]:
                            continue
                        if prev["is_abnormal"]:
                            consecutive += 1
                        else:
                            break
                alert = is_abnormal and consecutive >= PERSISTENCE_REQUIRED

        enriched = dict(row)
        enriched["quality_ok"] = stored_quality_ok
        enriched["is_abnormal"] = is_abnormal
        enriched["anomaly_score"] = score
        enriched["alert"] = alert
        history.append(enriched)
        outputs.append(enriched)

    return outputs


def compute_metrics(all_runs: list[list[dict[str, Any]]]) -> dict[str, Any]:
    tp = fp = fn = tn = 0
    bad_signal_fp = 0
    bad_signal_total = 0
    normal_fp = 0
    normal_total = 0
    missing_fp = 0
    missing_total = 0

    event_detected = 0
    event_total = 0
    detection_times: list[float] = []
    per_event_type: dict[str, dict[str, Any]] = {
        k: {"detected": 0, "total": 0, "latencies": []} for k in sorted(CLINICAL_EVENT_SCENARIOS)
    }

    for run in all_runs:
        for row in run:
            y_true = row["scenario_label"] in CLINICAL_EVENT_SCENARIOS
            y_pred = row["alert"]
            if y_true and y_pred:
                tp += 1
            elif not y_true and y_pred:
                fp += 1
            elif y_true and not y_pred:
                fn += 1
            else:
                tn += 1

            if row["scenario_label"] == "bad_signal":
                bad_signal_total += 1
                if y_pred:
                    bad_signal_fp += 1
            elif row["scenario_label"] == "normal":
                normal_total += 1
                if y_pred:
                    normal_fp += 1
            elif row["scenario_label"] == "missing_packets":
                missing_total += 1
                if y_pred:
                    missing_fp += 1

        idx = 0
        while idx < len(run):
            label = run[idx]["scenario_label"]
            if label in CLINICAL_EVENT_SCENARIOS:
                start = idx
                while idx < len(run) and run[idx]["scenario_label"] == label:
                    idx += 1
                segment = run[start:idx]
                event_total += 1
                per_event_type[label]["total"] += 1
                first_alert_offset = next((i for i, r in enumerate(segment) if r["alert"]), None)
                if first_alert_offset is not None:
                    event_detected += 1
                    per_event_type[label]["detected"] += 1
                    latency_sec = (first_alert_offset + 1) * SAMPLING_INTERVAL_SECONDS
                    detection_times.append(latency_sec)
                    per_event_type[label]["latencies"].append(latency_sec)
            else:
                idx += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    false_alert_rate = fp / (fp + tn) if (fp + tn) else 0.0
    mean_detection_sec = float(np.mean(detection_times)) if detection_times else None

    per_event_summary = {}
    for k, info in per_event_type.items():
        per_event_summary[k] = {
            "detected": info["detected"],
            "total": info["total"],
            "event_recall": round(info["detected"] / info["total"], 4) if info["total"] else 0.0,
            "mean_detection_sec": round(float(np.mean(info["latencies"])), 2) if info["latencies"] else None,
        }

    return {
        "reading_level": {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "false_alert_rate": round(false_alert_rate, 4),
        },
        "false_alerts_breakdown": {
            "normal_fp": normal_fp,
            "normal_total": normal_total,
            "bad_signal_fp": bad_signal_fp,
            "bad_signal_total": bad_signal_total,
            "missing_fp": missing_fp,
            "missing_total": missing_total,
        },
        "event_level": {
            "events_detected": event_detected,
            "events_total": event_total,
            "event_recall": round(event_detected / event_total, 4) if event_total else 0.0,
            "mean_detection_time_sec": round(mean_detection_sec, 2) if mean_detection_sec is not None else None,
            "by_scenario": per_event_summary,
        },
    }


def save_charts(sample_run: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    report_dir = ROOT_DIR / "report"
    report_dir.mkdir(parents=True, exist_ok=True)

    # Chart 1: Sample patient timeline (SpO2, Heart Rate, Anomaly Score, Alerts)
    x = [i * SAMPLING_INTERVAL_SECONDS / 60.0 for i in range(len(sample_run))]
    spo2 = [r["spo2"] for r in sample_run]
    hr = [r["heart_rate"] for r in sample_run]
    scores = [r["anomaly_score"] for r in sample_run]
    alerts_x = [x[i] for i, r in enumerate(sample_run) if r["alert"]]
    alerts_s = [scores[i] for i, r in enumerate(sample_run) if r["alert"]]

    fig, axes = plt.subplots(3, 1, figsize=(8.2, 6.2), sharex=True)

    colors = {
        "low_spo2_tachycardia": ("#fecaca", "Low SpO2 + HR"),
        "fever": ("#fed7aa", "Fever"),
        "subtle_drift": ("#ddd6fe", "Subtle Drift"),
        "bad_signal": ("#e2e8f0", "Bad Signal"),
        "missing_packets": ("#fef08a", "Missing Packets"),
    }

    labeled: set[str] = set()
    idx = 0
    while idx < len(sample_run):
        lbl = sample_run[idx]["scenario_label"]
        start = idx
        while idx < len(sample_run) and sample_run[idx]["scenario_label"] == lbl:
            idx += 1
        if lbl in colors:
            c, text = colors[lbl]
            for ax_i, ax in enumerate(axes):
                ax.axvspan(
                    x[start],
                    x[idx - 1],
                    color=c,
                    alpha=0.55,
                    label=text if (ax_i == 0 and lbl not in labeled) else None,
                )
            labeled.add(lbl)

    axes[0].plot(x, spo2, color="#0f766e", linewidth=1.6)
    axes[0].axhline(92.0, color="#dc2626", linestyle="--", linewidth=1.0)
    axes[0].set_ylabel("SpO2 (%)")
    axes[0].set_title("Simulated Patient Timeline (Seed 201) — Hybrid Detector Output", pad=24)
    axes[0].legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 1.18),
        ncol=5,
        fontsize=7.5,
        frameon=True,
    )
    axes[0].grid(alpha=0.25)

    axes[1].plot(x, hr, color="#0284c7", linewidth=1.6)
    axes[1].axhline(110.0, color="#dc2626", linestyle="--", linewidth=1.0)
    axes[1].set_ylabel("Heart Rate (bpm)")
    axes[1].grid(alpha=0.25)

    axes[2].plot(x, scores, color="#334155", linewidth=1.4, label="Isolation Forest score")
    axes[2].axhline(0.0, color="#64748b", linestyle="--", linewidth=1.0)
    axes[2].scatter(alerts_x, alerts_s, color="#dc2626", s=26, zorder=5, label="Raised alert")
    axes[2].set_ylabel("Anomaly Score")
    axes[2].set_xlabel("Time (minutes)")
    axes[2].legend(loc="upper right", fontsize=8)
    axes[2].grid(alpha=0.25)

    fig.tight_layout()
    fig.savefig(report_dir / "fig_timeline.png", dpi=220)
    plt.close(fig)

    # Chart 2: Method comparison bar chart
    modes = ["hybrid_ungated", "rules_only", "iforest_only", "hybrid_gated"]
    labels = ["Hybrid\n(No Gates)", "Safety Rules\nOnly", "Isolation\nForest Only", "Hybrid\n(Proposed)"]
    prec = [summary[m]["reading_level"]["precision"] for m in modes]
    rec = [summary[m]["reading_level"]["recall"] for m in modes]
    f1s = [summary[m]["reading_level"]["f1"] for m in modes]
    far = [summary[m]["reading_level"]["false_alert_rate"] for m in modes]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.2, 3.4))
    pos = np.arange(len(modes))
    width = 0.25
    ax1.bar(pos - width, prec, width, label="Precision", color="#0284c7")
    ax1.bar(pos, rec, width, label="Recall", color="#0f766e")
    ax1.bar(pos + width, f1s, width, label="F1 Score", color="#6366f1")
    ax1.set_xticks(pos)
    ax1.set_xticklabels(labels, fontsize=8)
    ax1.set_ylim(0, 1.08)
    ax1.set_ylabel("Score")
    ax1.set_title("Detection Quality (5 Unseen Seeds)")
    ax1.legend(fontsize=8)
    ax1.grid(axis="y", alpha=0.25)

    bar_colors = ["#dc2626", "#f59e0b", "#0284c7", "#15803d"]
    bars = ax2.bar(pos, [v * 100 for v in far], width=0.5, color=bar_colors)
    ax2.set_xticks(pos)
    ax2.set_xticklabels(labels, fontsize=8)
    ax2.set_ylim(0, max(22.0, max(far) * 125.0))
    ax2.set_ylabel("False Alert Rate (%)")
    ax2.set_title("False Alerts on Non-Event Readings")
    ax2.grid(axis="y", alpha=0.25)
    for bar, val in zip(bars, far):
        ax2.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.4,
            f"{val * 100:.1f}%",
            ha="center",
            fontsize=8,
        )

    fig.tight_layout()
    fig.savefig(report_dir / "fig_comparison.png", dpi=220)
    plt.close(fig)


def main() -> None:
    detector = EarlyWarningDetector(random_state=42, baseline_samples=360)
    modes = ("hybrid_ungated", "rules_only", "iforest_only", "hybrid_gated")

    streams = [
        [r.model_dump() for r in generate_stream(TEST_SCHEDULE, seed=seed)]
        for seed in TEST_SEEDS
    ]

    summary: dict[str, Any] = {}
    sample_hybrid_run: list[dict[str, Any]] = []

    for mode in modes:
        runs = [run_mode(detector, stream, mode) for stream in streams]
        summary[mode] = compute_metrics(runs)
        if mode == "hybrid_gated":
            sample_hybrid_run = runs[0]

    output = {
        "seeds": TEST_SEEDS,
        "readings_per_seed": len(streams[0]),
        "total_readings": len(streams[0]) * len(TEST_SEEDS),
        "sampling_interval_sec": SAMPLING_INTERVAL_SECONDS,
        "window_size": WINDOW_SIZE,
        "min_signal_quality": MIN_SIGNAL_QUALITY,
        "persistence_required": PERSISTENCE_REQUIRED,
        "results": summary,
    }

    results_path = ROOT_DIR / "eval" / "results.json"
    results_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    save_charts(sample_hybrid_run, summary)

    print("=== Evaluation Summary (5 unseen seeds, 1,050 readings total) ===")
    for mode in modes:
        rl = summary[mode]["reading_level"]
        ev = summary[mode]["event_level"]
        fb = summary[mode]["false_alerts_breakdown"]
        print(
            f"{mode:15s} | P={rl['precision']:.3f} R={rl['recall']:.3f} F1={rl['f1']:.3f} "
            f"| FAR={rl['false_alert_rate']*100:5.2f}% (bad_sig_fp={fb['bad_signal_fp']}/{fb['bad_signal_total']}) "
            f"| Events={ev['events_detected']}/{ev['events_total']} "
            f"| Latency={ev['mean_detection_time_sec']}s"
        )


if __name__ == "__main__":
    main()
