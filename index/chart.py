"""Chart the history in results.csv.

The x axis is one category per recorded run, not a time axis: runs are 15 days
apart, so a real date axis spends most of its width on empty space.
"""
import csv
import os
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ORDER = ["pymupdf", "pdftotext", "pdfplumber", "pypdf", "docling"]
COLORS = {"pymupdf": "#1b6ca8", "pdftotext": "#c0392b", "pdfplumber": "#1e8449",
          "pypdf": "#8e44ad", "docling": "#d68910"}
PANELS = [("text_accuracy", "Text accuracy", (0, 1)),
          ("reading_order", "Reading order (Kendall tau)", (-1, 1)),
          ("pages_per_second", "Pages per second (log scale)", None)]


def load(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for k in ("text_accuracy", "word_recall", "reading_order",
                      "reading_order_coverage", "pages_per_second", "peak_rss_mb"):
                r[k] = float(r[k]) if r.get(k) not in (None, "") else None
            r["when"] = datetime.strptime(r["run_at"], "%Y-%m-%dT%H:%M:%SZ")
            rows.append(r)
    return rows


def build(results_path, site_dir, filename="chart.png"):
    rows = load(results_path)
    os.makedirs(site_dir, exist_ok=True)
    parsers = [p for p in ORDER if any(r["parser"] == p for r in rows)]
    parsers += sorted({r["parser"] for r in rows} - set(parsers))

    run_ids = sorted({r["run_id"] for r in rows})
    xpos = {rid: i for i, rid in enumerate(run_ids)}
    labels = []
    for rid in run_ids:
        when = datetime.strptime(rid, "%Y-%m-%dT%H:%M:%SZ")
        labels.append(when.strftime("%d %b\n%H:%M UTC"))

    # a small spread so parsers with equal values stay visible on the same run
    spread = {p: (i - (len(parsers) - 1) / 2) * 0.055 for i, p in enumerate(parsers)}

    fig, axes = plt.subplots(len(PANELS), 1, figsize=(9, 8.4), sharex=True)
    for ax, (key, label, ylim) in zip(axes, PANELS):
        for p in parsers:
            pts = sorted((xpos[r["run_id"]] + spread[p], r[key]) for r in rows
                         if r["parser"] == p and r[key] is not None)
            if not pts:
                continue
            xs, ys = zip(*pts)
            ax.plot(xs, ys, marker="o", markersize=5, linewidth=1.5,
                    color=COLORS.get(p, "#555555"), label=p)
        ax.set_ylabel(label, fontsize=9)
        ax.grid(True, axis="y", color="#e8e8e8", linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.set_xlim(-0.6, len(run_ids) - 0.4)
        if ylim:
            ax.set_ylim(*ylim)
        if key == "pages_per_second":
            ax.set_yscale("log")
        ax.tick_params(labelsize=8)

    axes[0].legend(loc="lower left", ncol=len(parsers), fontsize=8, frameon=False,
                   bbox_to_anchor=(0, 1.02))
    axes[0].set_title("Free PDF parsers on the same corpus, over time", fontsize=11, pad=26)
    axes[-1].set_xticks(range(len(run_ids)))
    axes[-1].set_xticklabels(labels, fontsize=8)
    axes[-1].set_xlabel("Recorded run", fontsize=9)
    fig.tight_layout()
    fig.subplots_adjust(left=0.13, right=0.97)
    path = os.path.join(site_dir, filename)
    fig.savefig(path, dpi=200, facecolor="white")
    plt.close(fig)
    return path
