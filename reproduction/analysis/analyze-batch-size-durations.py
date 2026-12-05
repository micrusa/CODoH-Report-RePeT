#!/usr/bin/env python3
"""Analyze per-trial and per-workload durations (avg, stddev, p50, p95, p99) for the batch-size sweeps."""

import argparse
import csv
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, stdev

import numpy as np

RESULTS = Path(__file__).resolve().parents[1] / "results"
DEFAULT_SWEEPS = (
    ("batch-size", "20261121T090954Z-28651"),
    ("batch-size-plus-probability", "20261122T161404Z-233772"),
)
BATCH_SIZES = (10, 20, 50, 256)
WORKLOADS = ("cold", "zipf", "warm")


def calc_stats(values):
    arr = np.array(values, dtype=float)
    avg_v = mean(values)
    sd_v = stdev(values) if len(values) >= 2 else 0.0
    p50, p95, p99 = np.percentile(arr, [50, 95, 99])
    return avg_v, sd_v, float(p50), float(p95), float(p99)


def fmt_min(sec: float) -> str:
    return f"{sec / 60.0:.2f}m"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="Output directory (default: reproduction/results/batch-size-durations-<timestamp>)")
    args = parser.parse_args()

    trial_rows = []
    by_exp_wl = defaultdict(list)
    by_exp_b_wl = defaultdict(list)
    all_wl = defaultdict(list)
    qps_by_exp_wl = defaultdict(list)
    qps_by_exp_b_wl = defaultdict(list)
    qps_all_wl = defaultdict(list)

    for experiment, sweep_id in DEFAULT_SWEEPS:
        for batch_size in BATCH_SIZES:
            for trial in range(1, 6):
                run_id = f"{experiment}-c5-b{batch_size}-trial{trial}-{sweep_id}"
                raw_dir = RESULTS / run_id / "raw"
                durations = {}
                iterations = {}
                for wl in WORKLOADS:
                    data = json.loads((raw_dir / f"codoh-full_{wl}.json").read_text())
                    durations[wl] = float(data["total_duration_s"])
                    iterations[wl] = int(data["iterations"])
                total_s = sum(durations.values())
                total_iter = sum(iterations.values())
                qps = {wl: iterations[wl] / durations[wl] for wl in WORKLOADS}
                qps["total"] = total_iter / total_s
                trial_rows.append((
                    experiment, sweep_id, batch_size, trial, run_id,
                    f"{durations['cold']:.3f}", f"{durations['zipf']:.3f}",
                    f"{durations['warm']:.3f}", f"{total_s:.3f}",
                    f"{qps['cold']:.3f}", f"{qps['zipf']:.3f}",
                    f"{qps['warm']:.3f}", f"{qps['total']:.3f}",
                ))
                for wl in (*WORKLOADS, "total"):
                    val = total_s if wl == "total" else durations[wl]
                    by_exp_wl[(experiment, wl)].append(val)
                    by_exp_b_wl[(experiment, batch_size, wl)].append(val)
                    all_wl[wl].append(val)
                    q_val = qps[wl]
                    qps_by_exp_wl[(experiment, wl)].append(q_val)
                    qps_by_exp_b_wl[(experiment, batch_size, wl)].append(q_val)
                    qps_all_wl[wl].append(q_val)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = args.output_dir or (RESULTS / f"batch-size-durations-{stamp}")
    out_dir.mkdir(parents=True, exist_ok=True)

    with (out_dir / "trials.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([
            "experiment", "sweep_id", "batch_size", "trial", "run_id",
            "cold_s", "zipf_s", "warm_s", "total_s",
            "cold_qps", "zipf_qps", "warm_qps", "total_qps",
        ])
        writer.writerows(trial_rows)

    summary_rows = []
    lines = [
        f"Batch-Size Experiment Trial Durations & QPS (UTC {stamp})",
        "Durations in seconds (10,000 queries per workload; 30,000 total per trial).",
        "",
        f"{'Experiment':<28} {'Workload':<7} {'N':>3} | {'Avg (s)':>8} {'Std (s)':>7} {'p50 (s)':>8} {'p95 (s)':>8} {'p99 (s)':>8} | {'Avg QPS':>8} {'Std QPS':>7} {'p50 QPS':>8} {'p95 QPS':>8} {'p99 QPS':>8}",
        "-" * 145,
    ]
    for exp_label in (*(e for e, _ in DEFAULT_SWEEPS), "combined"):
        for wl in (*WORKLOADS, "total"):
            vals = all_wl[wl] if exp_label == "combined" else by_exp_wl[(exp_label, wl)]
            q_vals = qps_all_wl[wl] if exp_label == "combined" else qps_by_exp_wl[(exp_label, wl)]
            avg_v, sd_v, p50, p95, p99 = calc_stats(vals)
            q_avg, q_sd, q_p50, q_p95, q_p99 = calc_stats(q_vals)
            summary_rows.append((
                exp_label, wl, len(vals),
                f"{avg_v:.3f}", f"{sd_v:.3f}", f"{p50:.3f}", f"{p95:.3f}", f"{p99:.3f}",
                f"{q_avg:.3f}", f"{q_sd:.3f}", f"{q_p50:.3f}", f"{q_p95:.3f}", f"{q_p99:.3f}",
            ))
            lines.append(
                f"{exp_label:<28} {wl:<7} {len(vals):>3} | "
                f"{avg_v:>8.2f} {sd_v:>7.2f} {p50:>8.2f} {p95:>8.2f} {p99:>8.2f} | "
                f"{q_avg:>8.2f} {q_sd:>7.2f} {q_p50:>8.2f} {q_p95:>8.2f} {q_p99:>8.2f}"
            )
        lines.append("-" * 145)

    with (out_dir / "summary.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([
            "experiment", "workload", "trials",
            "avg_s", "stddev_s", "p50_s", "p95_s", "p99_s",
            "avg_qps", "stddev_qps", "p50_qps", "p95_qps", "p99_qps",
        ])
        writer.writerows(summary_rows)

    by_b_rows = []
    for experiment, _ in DEFAULT_SWEEPS:
        for batch_size in BATCH_SIZES:
            for wl in (*WORKLOADS, "total"):
                vals = by_exp_b_wl[(experiment, batch_size, wl)]
                q_vals = qps_by_exp_b_wl[(experiment, batch_size, wl)]
                avg_v, sd_v, p50, p95, p99 = calc_stats(vals)
                q_avg, q_sd, q_p50, q_p95, q_p99 = calc_stats(q_vals)
                by_b_rows.append((
                    experiment, batch_size, wl, len(vals),
                    f"{avg_v:.3f}", f"{sd_v:.3f}", f"{p50:.3f}", f"{p95:.3f}", f"{p99:.3f}",
                    f"{q_avg:.3f}", f"{q_sd:.3f}", f"{q_p50:.3f}", f"{q_p95:.3f}", f"{q_p99:.3f}",
                ))
    with (out_dir / "by-batch-size.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([
            "experiment", "batch_size", "workload", "trials",
            "avg_s", "stddev_s", "p50_s", "p95_s", "p99_s",
            "avg_qps", "stddev_qps", "p50_qps", "p95_qps", "p99_qps",
        ])
        writer.writerows(by_b_rows)

    summary_text = "\n".join(lines) + "\n"
    (out_dir / "summary.txt").write_text(summary_text)
    print(summary_text)
    print(f"Saved to: {out_dir}")


if __name__ == "__main__":
    main()
