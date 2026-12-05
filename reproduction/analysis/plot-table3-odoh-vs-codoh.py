#!/usr/bin/env python3
"""Plot median E2E latency for ODoH vs. Full CODoH across all workloads for the original paper and our Table 3 replication."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

WORKLOADS = (("cold", "Cold"), ("zipf", "Zipf"), ("warm", "Warm"))

# Original Table 3 median (p50) end-to-end latencies on Azure (Niroula et al., 2026)
ORIGINAL_MS = {
    "odoh": {"cold": 108.49, "zipf": 48.59, "warm": 47.97},
    "codoh-full": {"cold": 97.20, "zipf": 22.34, "warm": 17.96},
}


def load_table3_p50(result_dir: Path):
    data = json.loads((result_dir / "plots" / "percentiles_trimmed.json").read_text())
    return {
        config: {workload: float(data[f"{config}_{workload}"]["p50"]) for workload, _ in WORKLOADS}
        for config in ("odoh", "codoh-full")
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "result_dir",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1]
        / "results"
        / "table3-e2e-20261120T143950Z-16482",
        help="Table 3 result directory containing plots/percentiles_trimmed.json",
    )
    parser.add_argument("--output-png", type=Path, help="Optional extra PNG output path")
    parser.add_argument("--output-pdf", type=Path, help="Optional extra PDF output path")
    args = parser.parse_args()

    repl = load_table3_p50(args.result_dir)

    series = [
        ("Original ODoH (Azure)", [ORIGINAL_MS["odoh"][w] for w, _ in WORKLOADS], "#cbd5e1"),
        ("Original Full CODoH (Azure)", [ORIGINAL_MS["codoh-full"][w] for w, _ in WORKLOADS], "#93c5fd"),
        ("Replication ODoH (IBM Cloud)", [repl["odoh"][w] for w, _ in WORKLOADS], "#475569"),
        ("Replication Full CODoH (IBM Cloud)", [repl["codoh-full"][w] for w, _ in WORKLOADS], "#1d4ed8"),
    ]

    fig, ax = plt.subplots(figsize=(9.0, 4.8), layout="constrained")
    x = np.arange(len(WORKLOADS))
    bar_width = 0.18
    pair_gap = 0.04
    offsets = np.array([
        -1.5 * bar_width - pair_gap / 2,
        -0.5 * bar_width - pair_gap / 2,
        0.5 * bar_width + pair_gap / 2,
        1.5 * bar_width + pair_gap / 2,
    ])

    ymax = max(v for _, vals, _ in series for v in vals)

    for offset, (label, values, color) in zip(offsets, series):
        bars = ax.bar(
            x + offset,
            values,
            width=bar_width * 0.94,
            color=color,
            edgecolor="#1e293b",
            linewidth=0.6,
            label=label,
            zorder=3,
        )
        for bar, val in zip(bars, values):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                val + ymax * 0.018,
                f"{val:.2f}",
                ha="center",
                va="bottom",
                fontsize=8.5,
                color="#0f172a",
            )

    ax.set_xticks(x)
    ax.set_xticklabels([label for _, label in WORKLOADS], fontsize=10.5)
    ax.set_xlabel("Workload")
    ax.set_ylabel("Median E2E latency (ms)")
    ax.set_ylim(0, ymax * 1.16)
    ax.set_title("Median End-to-End Latency: ODoH vs. Full CODoH (Original vs. IBM Cloud Replication)")
    ax.grid(axis="y", alpha=0.25, zorder=0)
    ax.legend(frameon=True, loc="upper right", ncol=2, fontsize=8.8)

    out_png = args.result_dir / "plots" / "odoh-vs-codoh-original-vs-replication.png"
    out_pdf = args.result_dir / "plots" / "odoh-vs-codoh-original-vs-replication.pdf"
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
