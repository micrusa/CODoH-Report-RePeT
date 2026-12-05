#!/usr/bin/env python3
"""Plot the zoomed tail CDF (y in [0.88, 1.00]) of Warm workload latencies for the p = 1/B batch-size sweep."""

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

RESULTS = Path(__file__).resolve().parents[1] / "results"
BATCH_CONFIGS = (
    (10, "0.1", "#93c5fd", 1.8),
    (20, "0.05", "#3b82f6", 1.8),
    (50, "0.02", "#1e3a8a", 1.8),
    (256, "1/256", "#ea580c", 2.3),
)


def load_warm_latencies(sweep_id: str, batch_size: int, warmup_skip: int = 1000) -> np.ndarray:
    latencies = []
    for trial in range(1, 6):
        csv_path = (
            RESULTS
            / f"batch-size-plus-probability-c5-b{batch_size}-trial{trial}-{sweep_id}"
            / "raw"
            / "codoh-full_warm.csv"
        )
        with csv_path.open(newline="") as file:
            for row in csv.DictReader(file):
                if int(row["query_num"]) <= warmup_skip:
                    continue
                if row["success"].lower() == "true":
                    latencies.append(float(row["latency_ms"]))
    if not latencies:
        raise ValueError(f"No warm latencies found for B={batch_size} in sweep {sweep_id}")
    return np.sort(np.array(latencies, dtype=float))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "sweep_id",
        nargs="?",
        default="20261122T161404Z-233772",
        help="Sweep ID for the batch-size-plus-probability experiment",
    )
    parser.add_argument("--output-png", type=Path, help="Optional extra PNG output path")
    parser.add_argument("--output-pdf", type=Path, help="Optional extra PDF output path")
    args = parser.parse_args()

    fig, ax = plt.subplots(figsize=(8.4, 4.7), layout="constrained")

    for batch_size, prob_str, color, lw in BATCH_CONFIGS:
        vals = load_warm_latencies(args.sweep_id, batch_size)
        cdf = np.arange(1, len(vals) + 1) / len(vals)
        ax.plot(
            vals,
            cdf,
            color=color,
            linewidth=lw,
            label=f"B = {batch_size} (p = {prob_str})",
            zorder=4 if batch_size == 256 else 3,
        )

    ax.set_xlim(28, 80)
    ax.set_ylim(0.88, 1.003)
    ax.set_yticks([0.88, 0.90, 0.92, 0.94, 0.96, 0.98, 1.00])
    ax.set_xlabel("End-to-end latency (ms)")
    ax.set_ylabel("Cumulative probability (CDF)")
    ax.set_title("Full CODoH (C5) Warm Workload Tail CDF by Batch Size (p = 1/B, 5 trials pooled)")
    ax.grid(True, alpha=0.25, zorder=0)
    ax.legend(frameon=True, loc="lower right", fontsize=9)

    out_dir = RESULTS / f"batch-size-plus-probability-comparison-{args.sweep_id}"
    out_png = out_dir / "warm-latency-cdf-zoomed.png"
    out_pdf = out_dir / "warm-latency-cdf-zoomed.pdf"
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
