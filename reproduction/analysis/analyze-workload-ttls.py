#!/usr/bin/env python3
"""Query live DNS A-record TTLs in parallel for warm, zipf, and cold workload domains and summarize avg, stddev, and median."""

import argparse
import csv
import math
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median, stdev

import dns.exception
import dns.resolver

RESULTS = Path(__file__).resolve().parents[1] / "results"
DEFAULT_RAW_DIR = (
    RESULTS
    / "batch-size-plus-probability-c5-b10-trial1-20261122T161404Z-233772"
    / "raw"
)
WORKLOADS = ("warm", "zipf", "cold")
NAMESERVERS = ("1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4", "9.9.9.9")


def load_workload_domains(raw_dir: Path):
    counts = {}
    for workload in WORKLOADS:
        path = raw_dir / f"codoh-full_{workload}.csv"
        counter = Counter()
        with path.open(newline="") as file:
            for row in csv.DictReader(file):
                domain = row["domain"].strip().rstrip(".")
                if domain:
                    counter[domain] += 1
        counts[workload] = counter
    return counts


def query_ttl(domain: str, idx: int, timeout: float = 2.0):
    resolver = dns.resolver.Resolver(configure=False)
    resolver.nameservers = [NAMESERVERS[idx % len(NAMESERVERS)], NAMESERVERS[(idx + 1) % len(NAMESERVERS)]]
    resolver.timeout = timeout
    resolver.lifetime = timeout * 1.8

    for attempt in range(2):
        try:
            answer = resolver.resolve(domain, "A")
            ttls = [rrset.ttl for rrset in answer.response.answer if rrset.ttl is not None]
            effective_ttl = min(ttls) if ttls else answer.rrset.ttl
            a_ttl = answer.rrset.ttl
            return domain, "ok", int(effective_ttl), int(a_ttl)
        except dns.resolver.NXDOMAIN:
            return domain, "nxdomain", None, None
        except dns.resolver.NoAnswer:
            return domain, "noanswer", None, None
        except dns.resolver.NoNameservers:
            if attempt == 0:
                resolver.nameservers = [NAMESERVERS[(idx + 2) % len(NAMESERVERS)]]
                continue
            return domain, "servfail", None, None
        except dns.exception.Timeout:
            if attempt == 0:
                resolver.nameservers = [NAMESERVERS[(idx + 2) % len(NAMESERVERS)]]
                continue
            return domain, "timeout", None, None
        except Exception as exc:
            return domain, f"error:{type(exc).__name__}", None, None
    return domain, "failed", None, None


def weighted_stats(pairs):
    """Compute weighted mean, stddev, and median from (value, weight) pairs."""
    total_w = sum(w for _, w in pairs)
    if total_w == 0:
        return None, None, None
    w_mean = sum(v * w for v, w in pairs) / total_w
    w_var = sum(w * (v - w_mean) ** 2 for v, w in pairs) / total_w
    w_sd = math.sqrt(w_var)
    sorted_pairs = sorted(pairs, key=lambda x: x[0])
    half = total_w / 2.0
    cum = 0.0
    w_med = sorted_pairs[-1][0]
    for v, w in sorted_pairs:
        cum += w
        if cum >= half:
            w_med = v
            break
    return w_mean, w_sd, w_med


def fmt(val):
    return "n/a" if val is None else f"{val:.2f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR, help="Directory with codoh-full_{warm,zipf,cold}.csv")
    parser.add_argument("--workers", type=int, default=64, help="Parallel DNS lookup threads (default: 64)")
    parser.add_argument("--output-dir", type=Path, help="Output directory (default: reproduction/results/workload-ttls-<timestamp>)")
    args = parser.parse_args()

    workload_counts = load_workload_domains(args.raw_dir)
    all_domains = sorted({d for counter in workload_counts.values() for d in counter})
    print(f"Resolving {len(all_domains)} unique domains across {WORKLOADS} using {args.workers} workers...")

    results = {}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(query_ttl, dom, i): dom for i, dom in enumerate(all_domains)}
        done = 0
        for future in as_completed(futures):
            dom, status, eff_ttl, a_ttl = future.result()
            results[dom] = (status, eff_ttl, a_ttl)
            done += 1
            if done % 2000 == 0 or done == len(all_domains):
                print(f"  progress: {done}/{len(all_domains)}")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = args.output_dir or (RESULTS / f"workload-ttls-{stamp}")
    out_dir.mkdir(parents=True, exist_ok=True)

    # Write per-domain TTLs
    with (out_dir / "domain-ttls.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["domain", "status", "effective_ttl_s", "a_record_ttl_s", "warm_queries", "zipf_queries", "cold_queries"])
        for dom in all_domains:
            status, eff_ttl, a_ttl = results[dom]
            writer.writerow([
                dom,
                status,
                "" if eff_ttl is None else eff_ttl,
                "" if a_ttl is None else a_ttl,
                workload_counts["warm"].get(dom, 0),
                workload_counts["zipf"].get(dom, 0),
                workload_counts["cold"].get(dom, 0),
            ])

    # Compute per-workload summaries
    summary_rows = []
    lines = [
        f"Source raw dir: {args.raw_dir}",
        f"Timestamp (UTC): {stamp}",
        "Note: effective_ttl_s = min TTL across answer section (CNAME + A records) from live recursive resolvers.",
        "",
        f"{'Workload':<8} {'Unique':>7} {'Resolved':>8} {'Failed':>7} | {'Avg (s)':>9} {'StdDev (s)':>11} {'Median (s)':>11} | {'W-Avg (s)':>10} {'W-Std (s)':>10} {'W-Med (s)':>10}",
        "-" * 106,
    ]
    for workload in WORKLOADS:
        counter = workload_counts[workload]
        ttls = [results[d][1] for d in counter if results[d][1] is not None]
        weighted_pairs = [(results[d][1], count) for d, count in counter.items() if results[d][1] is not None]
        resolved = len(ttls)
        failed = len(counter) - resolved

        avg_v = mean(ttls) if ttls else None
        sd_v = stdev(ttls) if len(ttls) >= 2 else (0.0 if len(ttls) == 1 else None)
        med_v = median(ttls) if ttls else None
        min_v = min(ttls) if ttls else None
        max_v = max(ttls) if ttls else None
        w_avg, w_sd, w_med = weighted_stats(weighted_pairs)

        summary_rows.append((
            workload,
            len(counter),
            resolved,
            failed,
            "" if avg_v is None else f"{avg_v:.4f}",
            "" if sd_v is None else f"{sd_v:.4f}",
            "" if med_v is None else f"{med_v:.4f}",
            "" if min_v is None else min_v,
            "" if max_v is None else max_v,
            "" if w_avg is None else f"{w_avg:.4f}",
            "" if w_sd is None else f"{w_sd:.4f}",
            "" if w_med is None else f"{w_med:.4f}",
        ))
        lines.append(
            f"{workload:<8} {len(counter):>7} {resolved:>8} {failed:>7} | "
            f"{fmt(avg_v):>9} {fmt(sd_v):>11} {fmt(med_v):>11} | "
            f"{fmt(w_avg):>10} {fmt(w_sd):>10} {fmt(w_med):>10}"
        )

    with (out_dir / "summary.csv").open("w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([
            "workload", "unique_domains", "resolved", "failed",
            "avg_ttl_s", "stddev_ttl_s", "median_ttl_s", "min_ttl_s", "max_ttl_s",
            "weighted_avg_ttl_s", "weighted_stddev_ttl_s", "weighted_median_ttl_s",
        ])
        writer.writerows(summary_rows)

    summary_text = "\n".join(lines) + "\n"
    (out_dir / "summary.txt").write_text(summary_text)
    print("\n" + summary_text)
    print(f"Saved to: {out_dir}")


if __name__ == "__main__":
    main()
