"""Plots and summarises perf_results.csv from SignalSculpt's CPU benchmarks.

Usage:
    python3 perf_plot.py perf_results.csv [--cpu "AMD Ryzen 5 5600X"]

Writes perf_modules.pdf, perf_scaling.pdf and perf_blocksize.pdf (plus .png copies)
and prints tables you can use in the Evaluation section.
"""
import argparse
import csv
from collections import defaultdict

import numpy as np
import matplotlib.pyplot as plt

# Same look as the other paper figures
plt.rcParams.update({
    "font.family": "STIXGeneral",
    "mathtext.fontset": "stix",
    "font.size": 8,
})

VOICES = 8  # PortFrames::maxChannels


def load(path):
    rows = []
    with open(path) as f:
        for r in csv.DictReader(f):
            for k in ("poly", "copies", "block"):
                r[k] = int(r[k])
            for k in ("fs", "median_us", "p99_us", "max_us", "budget_us",
                      "load_median_pct", "load_p99_pct", "ns_per_sample"):
                r[k] = float(r[k])
            rows.append(r)
    return rows


def style(ax):
    ax.tick_params(length=2, labelsize=7)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def save(fig, name):
    fig.tight_layout(pad=0.3)
    fig.savefig(f"{name}.pdf", bbox_inches="tight")
    fig.savefig(f"{name}.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------- per-module cost
def modules(rows):
    m = {(r["patch"], r["poly"]): r for r in rows if r["experiment"] == "modules"}
    order = ["empty", "wave", "wave+filter", "wave+filter+env"]
    labels = ["Engine", "Wave", "Filter", "Envelope"]

    cost = {}  # (label, poly) -> ns per sample added by that module
    for poly in (0, 1):
        prev = 0.0
        for patch, label in zip(order, labels):
            ns = m[(patch, poly)]["ns_per_sample"]
            cost[(label, poly)] = max(ns - prev, 0.0)
            prev = ns

    print("\nPer-module cost (44.1 kHz, 512-sample blocks), median")
    print(f"{'Module':<10}{'1 voice (ns/sample)':>22}{'8 voices (ns/sample)':>23}"
          f"{'per voice (ns)':>17}{'% of budget, 8 v':>19}")
    budget_ns = 1e9 / 44100.0
    for label in labels:
        mono, poly = cost[(label, 0)], cost[(label, 1)]
        print(f"{label:<10}{mono:>22.1f}{poly:>23.1f}{poly / VOICES:>17.1f}"
              f"{100 * poly / budget_ns:>18.2f}%")
    print("  (Engine = static I/O nodes and the per-sample loop with no modules.)")
    print("  (With 1 voice the envelope has no gate connected, so it is idle.)")

    fig, ax = plt.subplots(figsize=(3.5, 1.7))
    x = np.arange(len(labels))
    w = 0.36
    ax.bar(x - w / 2 - 0.01, [cost[(l, 0)] for l in labels], w,
           color="white", edgecolor="black", linewidth=0.7, label="1 voice")
    ax.bar(x + w / 2 + 0.01, [cost[(l, 1)] for l in labels], w,
           color="0.35", edgecolor="black", linewidth=0.7, label=f"{VOICES} voices")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Time per sample (ns)")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2,
              fontsize=6.5, frameon=False)
    style(ax)
    save(fig, "perf_modules")


# ---------------------------------------------------------------- scaling
def scaling(rows):
    s = [r for r in rows if r["experiment"] == "scaling"]
    fig, ax = plt.subplots(figsize=(3.5, 1.9))

    print("\nScaling with number of full voices (wave+filter+env), 44.1 kHz / 512")
    print(f"{'Copies':>7}{'1 voice med %':>15}{'8 voices med %':>16}{'8 voices p99 %':>16}")

    series = {}
    for poly in (0, 1):
        pts = sorted((r for r in s if r["poly"] == poly), key=lambda r: r["copies"])
        series[poly] = pts

    copies = [r["copies"] for r in series[1]]
    for i, n in enumerate(copies):
        mono = series[0][i]["load_median_pct"] if i < len(series[0]) else float("nan")
        print(f"{n:>7}{mono:>15.2f}{series[1][i]['load_median_pct']:>16.2f}"
              f"{series[1][i]['load_p99_pct']:>16.2f}")

    for poly, marker, face, label in ((0, "o", "white", "1 voice"),
                                      (1, "s", "black", f"{VOICES} voices")):
        pts = series[poly]
        n = np.array([r["copies"] for r in pts])
        load = np.array([r["load_median_pct"] for r in pts])
        ax.plot(n, load, color="black", linewidth=1.0, marker=marker, markersize=3.5,
                markerfacecolor=face, markeredgewidth=0.7, label=f"{label}, median")

        # Linear fit: load = a * copies + b, and where it would hit 100%
        a, b = np.polyfit(n, load, 1)
        limit = (100 - b) / a if a > 0 else float("inf")
        print(f"  {label}: {a:.2f}% per copy (fit), ~{limit:.0f} copies before 100% of budget")

    pts = series[1]
    ax.plot([r["copies"] for r in pts], [r["load_p99_pct"] for r in pts],
            color="0.5", linewidth=0.9, linestyle="--", marker="s", markersize=3,
            markerfacecolor="0.5", markeredgewidth=0, label=f"{VOICES} voices, 99th pct.")

    ax.axhline(100, color="0.6", linewidth=0.5, zorder=0)
    ax.text(max(copies) * 0.02, 101, "real-time limit", fontsize=6.5, color="0.35", va="bottom")

    # Linear x-axis: a straight line here means cost grows linearly with patch size
    ax.set_xlim(0, max(copies) * 1.04)
    ax.set_xticks([0] + [c for c in copies if c >= 4])
    ax.set_xlabel("Patch copies (Wave + Filter + Envelope)")
    ax.set_ylabel("Real-time budget used (%)")
    ax.set_ylim(bottom=0)
    ax.legend(loc="upper left", fontsize=6.5, frameon=False)
    style(ax)
    save(fig, "perf_scaling")


# ---------------------------------------------------------------- block size
def blocksize(rows):
    b = sorted((r for r in rows if r["experiment"] == "blocksize"), key=lambda r: r["block"])
    print("\nBlock size (4 full voices, 8 voices each, 44.1 kHz)")
    print(f"{'Block':>7}{'ns/sample':>12}{'median %':>11}{'p99 %':>9}")
    for r in b:
        print(f"{r['block']:>7}{r['ns_per_sample']:>12.1f}{r['load_median_pct']:>11.2f}"
              f"{r['load_p99_pct']:>9.2f}")
    ns = np.array([r["ns_per_sample"] for r in b])
    print(f"  spread: {100 * (ns.max() - ns.min()) / ns.mean():.1f}% of the mean")

    fig, ax = plt.subplots(figsize=(3.5, 1.6))
    blocks = [r["block"] for r in b]
    ax.plot(blocks, ns, color="black", linewidth=1.0, marker="o", markersize=3.5,
            markerfacecolor="white", markeredgewidth=0.7)
    ax.set_xscale("log", base=2)
    ax.set_xticks(blocks)
    ax.set_xticklabels([str(x) for x in blocks])
    ax.set_ylim(0, ns.max() * 1.25)
    ax.set_xlabel("Block size (samples)")
    ax.set_ylabel("Time per sample (ns)")
    style(ax)
    save(fig, "perf_blocksize")


# ---------------------------------------------------------------- sample rate
def samplerate(rows):
    s = sorted((r for r in rows if r["experiment"] == "samplerate"), key=lambda r: r["fs"])
    if not s:
        return
    print("\nSample rate (4 full voices, 8 voices each, 512-sample blocks)")
    print(f"{'fs (Hz)':>9}{'ns/sample':>12}{'median %':>11}{'p99 %':>9}")
    for r in s:
        print(f"{r['fs']:>9.0f}{r['ns_per_sample']:>12.1f}{r['load_median_pct']:>11.2f}"
              f"{r['load_p99_pct']:>9.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--cpu", default=None, help="CPU name, printed with the results")
    args = ap.parse_args()

    rows = load(args.csv)
    if args.cpu:
        print(f"CPU: {args.cpu}")
    modules(rows)
    scaling(rows)
    blocksize(rows)
    samplerate(rows)
    print("\nWrote perf_modules.pdf, perf_scaling.pdf, perf_blocksize.pdf")


if __name__ == "__main__":
    main()