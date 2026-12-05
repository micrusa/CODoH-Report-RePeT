#!/usr/bin/env python3
"""Plot Warm workload p50, p95, and p99 end-to-end latency by batch size (p = 1/B) with ±1 std. dev. error bars."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

BATCH_SIZES = (10, 20, 50, 256)
PERCENTILES = (("p50_ms", "p50", "#93c5fd"), ("p95_ms", "p95", "#2563eb"), ("p99_ms", "p99", "#1e3a8a"))


def format_probability(prob: float) -> str:
    if abs(prob - 1.0 / 256.0) < 1e-9:
        return "1/256"
    return f"{prob:g}"


def load_warm_latencies(trials_csv: Path):
    grouped = defaultdict(list)
    probs = {}
    with trials_csv.open(newline="") as file:
        for row in csv.DictReader(file):
            if row["workload"] != "warm":
                continue
            batch_size = int(row["batch_size"])
            if row.get("commit_probability"):
                probs[batch_size] = float(row["commit_probability"])
            for col, _, _ in PERCENTILES:
                grouped[(batch_size, col)].append(float(row[col]))

    stats = {}
    for batch_size in BATCH_SIZES:
        for col, _, _ in PERCENTILES:
            values = grouped[(batch_size, col)]
            if len(values) < 2:
                raise ValueError(f"Expected at least 2 trials for B={batch_size}, {col}")
            stats[(batch_size, col)] = (mean(values), stdev(values))
    return stats, probs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "comparison_dir",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1]
        / "results"
        / "batch-size-plus-probability-comparison-20261122T161404Z-233772",
        help="Comparison directory containing trials.csv",
    )
    parser.add_argument("--output-png", type=Path, help="Optional extra PNG output path")
    parser.add_argument("--output-pdf", type=Path, help="Optional extra PDF output path")
    args = parser.parse_args()

    stats, probs = load_warm_latencies(args.comparison_dir / "trials.csv")

    fig, ax = plt.subplots(figsize=(8.4, 4.6), layout="constrained")
    x = np.arange(len(BATCH_SIZES))
    bar_width = 0.24
    offsets = (np.arange(len(PERCENTILES)) - (len(PERCENTILES) - 1) / 2) * bar_width

    ymax = max(
        stats[(b, col)][0] + stats[(b, col)][1]
        for b in BATCH_SIZES
        for col, _, _ in PERCENTILES
    )

    for offset, (col, label, color) in zip(offsets, PERCENTILES):
        means = [stats[(b, col)][0] for b in BATCH_SIZES]
        sds = [stats[(b, col)][1] for b in BATCH_SIZES]
        bars = ax.bar(
            x + offset,
            means,
            width=bar_width * 0.92,
            yerr=sds,
            capsize=3.5,
            color=color,
            edgecolor="#1e293b",
            linewidth=0.6,
            error_kw={"ecolor": "#0f172a", "elinewidth": 1.1, "capthick": 1.1},
            label=label,
            zorder=3,
        )
        for bar, val, err in zip(bars, means, sds):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                val + err + ymax * 0.02,
                f"{val:.1f}",
                ha="center",
                va="bottom",
                fontsize=8.5,
                color="#0f172a",
            )

    xticklabels = [
        f"B = {b}\n(p = {format_probability(probs[b])})" if b in probs else f"B = {b}"
        for b in BATCH_SIZES
    ]
    ax.set_xticks(x)
    ax.set_xticklabels(xticklabels, fontsize=9.8)
    ax.set_xlabel("Batch size (constant insertion budget, p = 1/B)")
    ax.set_ylabel("End-to-end latency (ms)")
    ax.set_ylim(0, ymax * 1.24)
    ax.set_title("Full CODoH (C5) Warm Workload Latency by Batch Size (p = 1/B, ±1 std. dev.)")
    ax.grid(axis="y", alpha=0.25, zorder=0)
    ax.legend(title="Percentile", frameon=True, loc="upper left", ncol=3)

    out_png = args.comparison_dir / "warm-latency-percentiles.png"
    out_pdf = args.comparison_dir / "warm-latency-percentiles.pdf"
    fig.savefig(out_png, dpi=200)
    fig.savefig(out_pdf)
    if args.output_png:
        args.output_png.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(args.output_png, dpi=200)
    if args.output_pdf:
        args.output_pdf.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(args.output_pdf)
    plt.close(fig)
    print(out_png)


if __name__ == "__main__":
    main()
