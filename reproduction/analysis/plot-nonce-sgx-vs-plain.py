#!/usr/bin/env python3
"""Plot nonce generation latency (Non-SGX vs. SGX) with ±1 std. dev. error bars for a Table 4 1M result directory."""

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def load_nonce_modes(result_dir: Path):
    kernel = (result_dir / "proxy-environment.txt").read_text().splitlines()[0].split()[2]
    data = {}
    with (result_dir / "medians.csv").open(newline="") as file:
        for row in csv.DictReader(file):
            if row["benchmark"] == "BenchmarkNonceGen_Only":
                data[row["mode"]] = (float(row["median_us_per_op"]), float(row["stddev_us_per_op"]))
    if "plain" not in data or "sgx" not in data:
        raise ValueError(f"BenchmarkNonceGen_Only (plain/sgx) not found in {result_dir / 'medians.csv'}")
    return kernel, data["plain"], data["sgx"]


def format_val_err(val: float, err: float) -> str:
    if val < 0.1:
        return f"{val:.4f} ± {err:.4f} µs"
    return f"{val:.3f} ± {err:.3f} µs"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result_dir", type=Path, help="Table 4 1M result directory")
    parser.add_argument("--output-png", type=Path, help="Optional extra PNG output path")
    parser.add_argument("--output-pdf", type=Path, help="Optional extra PDF output path")
    args = parser.parse_args()

    kernel, (plain_med, plain_sd), (sgx_med, sgx_sd) = load_nonce_modes(args.result_dir)
    major_minor = ".".join(kernel.split(".")[:2])
    ratio = sgx_med / plain_med

    labels = ["Non-SGX (Plain)", "SGX"]
    medians = [plain_med, sgx_med]
    sds = [plain_sd, sgx_sd]
    colors = ("#93c5fd", "#1d4ed8")

    fig, ax = plt.subplots(figsize=(6.4, 4.3), layout="constrained")
    x = np.arange(len(labels))
    bars = ax.bar(
        x,
        medians,
        width=0.45,
        yerr=sds,
        capsize=5,
        color=colors,
        edgecolor="#1e293b",
        linewidth=0.6,
        error_kw={"ecolor": "#0f172a", "elinewidth": 1.2, "capthick": 1.2},
        zorder=3,
    )

    ymax = max(m + s for m, s in zip(medians, sds))
    for bar, val, err in zip(bars, medians, sds):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            val + err + ymax * 0.03,
            format_val_err(val, err),
            ha="center",
            va="bottom",
            fontsize=9.2,
            color="#0f172a",
        )

    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=10.5)
    ax.set_ylabel("Median latency (µs/op)")
    ax.set_ylim(0, ymax * 1.20)
    ax.set_title(
        f"Nonce Generation: Non-SGX vs. SGX — Linux {major_minor} ({kernel})\n"
        f"1M ops/trial, 5 trials (SGX/Plain = {ratio:.2f}×)"
    )
    ax.grid(axis="y", alpha=0.25, zorder=0)

    out_png = args.result_dir / "nonce-gen-plain-vs-sgx.png"
    out_pdf = args.result_dir / "nonce-gen-plain-vs-sgx.pdf"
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
