#!/usr/bin/env python3
"""Plot ORAM cache read latency (Plain vs. SGX) across capacities for the original Azure paper and our IBM Cloud replication (with ±1 std. dev.)."""

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

CAPACITIES = (256, 512, 1024, 2048)

# Original Table 5 median ORAM read latencies on Azure (Niroula et al., 2026), in µs
ORIGINAL_US = {
    "plain": {256: 108.0, 512: 103.0, 1024: 99.0, 2048: 107.0},
    "sgx": {256: 223.0, 512: 222.0, 1024: 228.0, 2048: 377.0},
}


def load_table5_oram(result_dir: Path):
    medians = {"plain": {}, "sgx": {}}
    sds = {"plain": {}, "sgx": {}}
    with (result_dir / "medians.csv").open(newline="") as file:
        for row in csv.DictReader(file):
            bench = row["benchmark"]
            if not bench.startswith("BenchmarkORAMCache_Get/N="):
                continue
            cap = int(bench.split("N=")[1])
            mode = row["mode"]
            if mode in medians:
                medians[mode][cap] = float(row["median_us_per_op"])
                sds[mode][cap] = float(row["stddev_us_per_op"])
    return medians, sds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "result_dir",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1]
        / "results"
        / "table5-cache-reads-20261122T111252Z-84017",
        help="Table 5 result directory containing medians.csv",
    )
    parser.add_argument("--output-png", type=Path, help="Optional extra PNG output path")
    parser.add_argument("--output-pdf", type=Path, help="Optional extra PDF output path")
    args = parser.parse_args()

    repl_med, repl_sd = load_table5_oram(args.result_dir)

    series = [
        ("Original ORAM Plain (Azure)", [ORIGINAL_US["plain"][c] for c in CAPACITIES], None, "#cbd5e1"),
        ("Original ORAM SGX (Azure)", [ORIGINAL_US["sgx"][c] for c in CAPACITIES], None, "#93c5fd"),
        (
            "Replication ORAM Plain (IBM Cloud)",
            [repl_med["plain"][c] for c in CAPACITIES],
            [repl_sd["plain"][c] for c in CAPACITIES],
            "#475569",
        ),
        (
            "Replication ORAM SGX (IBM Cloud)",
            [repl_med["sgx"][c] for c in CAPACITIES],
            [repl_sd["sgx"][c] for c in CAPACITIES],
            "#1d4ed8",
        ),
    ]

    fig, ax = plt.subplots(figsize=(9.6, 4.9), layout="constrained")
    x = np.arange(len(CAPACITIES))
    bar_width = 0.18
    pair_gap = 0.04
    offsets = np.array([
        -1.5 * bar_width - pair_gap / 2,
        -0.5 * bar_width - pair_gap / 2,
        0.5 * bar_width + pair_gap / 2,
        1.5 * bar_width + pair_gap / 2,
    ])

    ymax = max(
        v + (s if s is not None else 0.0)
        for _, vals, errs, _ in series
        for v, s in zip(vals, errs or [0.0] * len(vals))
    )

    for offset, (label, values, errs, color) in zip(offsets, series):
        bars = ax.bar(
            x + offset,
            values,
            width=bar_width * 0.94,
            yerr=errs,
            capsize=3.5 if errs else 0,
            color=color,
            edgecolor="#1e293b",
            linewidth=0.6,
            error_kw={"ecolor": "#0f172a", "elinewidth": 1.1, "capthick": 1.1} if errs else {},
            label=label,
            zorder=3,
        )
        for idx, (bar, val) in enumerate(zip(bars, values)):
            err = errs[idx] if errs else 0.0
            text = f"{val:.0f}" if errs is None else f"{val:.1f}"
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                val + err + ymax * 0.018,
                text,
                ha="center",
                va="bottom",
                fontsize=8.2,
                color="#0f172a",
            )

    ax.set_xticks(x)
    ax.set_xticklabels([str(c) for c in CAPACITIES], fontsize=10.5)
    ax.set_xlabel("Cache capacity (entries)")
    ax.set_ylabel("Median ORAM read latency (µs/op)")
    ax.set_ylim(0, ymax * 1.16)
    ax.set_title("ORAM Cache Read Latency: Original (Azure) vs. Replication (IBM Cloud, ±1 std. dev.)")
    ax.grid(axis="y", alpha=0.25, zorder=0)
    ax.legend(frameon=True, loc="upper left", ncol=2, fontsize=8.8)

    out_png = args.result_dir / "cache-read-og-vs-replication.png"
    out_pdf = args.result_dir / "cache-read-og-vs-replication.pdf"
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
