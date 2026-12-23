#!/usr/bin/env python3
"""Run every parser over the corpus, score it, and append one row per parser.

    python3 index/run.py                     # the scheduled run
    python3 index/run.py --skip-docling      # quicker local check
    python3 index/run.py --results /tmp/dev.csv   # scratch results file

Nothing here rewrites history: rows are only ever appended to the results CSV.
"""
import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from corpus import fetch as corpus_fetch          # noqa: E402
from index.score import score_document            # noqa: E402

ALL_PARSERS = ["pdftotext", "pymupdf", "pypdf", "pdfplumber", "docling"]
COLUMNS = ["run_at", "run_id", "runner", "parser", "parser_version",
           "docs_ok", "docs_total", "pages", "text_accuracy", "word_recall",
           "reading_order", "reading_order_coverage", "pages_per_second",
           "peak_rss_mb", "status", "note", "corpus_sha"]


def corpus_sha(manifest):
    h = hashlib.sha256()
    for d in sorted(manifest["documents"], key=lambda x: x["id"]):
        h.update(f"{d['id']}:{d['sha256']}:{d.get('gt_sha256','')}".encode())
    return h.hexdigest()[:12]


def load_gt(doc_id):
    path = os.path.join(ROOT, "corpus", "ground_truth", doc_id + ".json")
    data = json.load(open(path, encoding="utf-8"))
    return [b["text"] for b in data["blocks"]]


def run_one(parser, manifest, pdf_dir, tmp_dir):
    docs = [d["id"] for d in manifest["documents"]]
    out = os.path.join(tmp_dir, f"parser-{parser}.json")
    cmd = [sys.executable, os.path.join(ROOT, "parsers", "run_parser.py"),
           "--parser", parser, "--pdf-dir", pdf_dir,
           "--docs", ",".join(docs), "--out", out]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if not os.path.exists(out):
        return {"parser": parser, "version": "unknown", "status": "failed",
                "error": (proc.stderr or proc.stdout or "worker produced no output")[-400:],
                "docs": {}, "seconds": time.time() - t0, "peak_rss_mb": None}
    return json.load(open(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parsers", default=",".join(ALL_PARSERS))
    ap.add_argument("--results", default=os.path.join(ROOT, "results", "results.csv"))
    ap.add_argument("--site", default=os.path.join(ROOT, "docs"))
    ap.add_argument("--runner", default="local", help="where this run happened, e.g. github-actions")
    ap.add_argument("--skip-docling", action="store_true")
    ap.add_argument("--skip-site", action="store_true")
    args = ap.parse_args()

    parsers = [p.strip() for p in args.parsers.split(",") if p.strip()]
    if args.skip_docling:
        parsers = [p for p in parsers if p != "docling"]

    now = datetime.now(timezone.utc).replace(microsecond=0)
    run_id = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    tmp_dir = os.path.join(ROOT, ".work")
    os.makedirs(tmp_dir, exist_ok=True)

    print(f"run {run_id} ({args.runner})")
    manifest, pdfs = corpus_fetch.fetch_all(quiet=True)
    csha = corpus_sha(manifest)
    gt = {d["id"]: load_gt(d["id"]) for d in manifest["documents"]}
    total_pages = manifest["total_pages"]
    print(f"corpus: {len(manifest['documents'])} documents, {total_pages} pages, sha {csha}")

    rows = []
    for parser in parsers:
        print(f"  {parser} ...", end="", flush=True)
        res = run_one(parser, manifest, os.path.join(ROOT, "corpus", "pdfs"), tmp_dir)
        per_doc = {}
        for doc_id, text in (res.get("docs") or {}).items():
            if not text or not text.strip():
                continue
            per_doc[doc_id] = score_document(gt[doc_id], text)

        # weight document scores by ground-truth length so long documents count more
        weights = {d["id"]: len(" ".join(gt[d["id"]])) for d in manifest["documents"]}
        def wmean(key):
            pairs = [(per_doc[i][key], weights[i]) for i in per_doc
                     if per_doc[i].get(key) is not None]
            if not pairs:
                return None
            tot = sum(w for _, w in pairs)
            return sum(v * w for v, w in pairs) / tot if tot else None

        taus = [per_doc[i]["reading_order"] for i in per_doc
                if per_doc[i].get("reading_order") is not None]
        pages_ok = sum(d["pages"] for d in manifest["documents"] if d["id"] in per_doc)
        secs = res.get("seconds") or 0.0

        row = {
            "run_at": run_id,
            "run_id": run_id,
            "runner": args.runner,
            "parser": parser,
            "parser_version": res.get("version") or "unknown",
            "docs_ok": len(per_doc),
            "docs_total": len(manifest["documents"]),
            "pages": pages_ok,
            "text_accuracy": wmean("text_accuracy"),
            "word_recall": wmean("word_recall"),
            "reading_order": (sum(taus) / len(taus)) if taus else None,
            "reading_order_coverage": wmean("reading_order_coverage"),
            "pages_per_second": (pages_ok / secs) if (pages_ok and secs) else None,
            "peak_rss_mb": res.get("peak_rss_mb"),
            "status": res.get("status") or "failed",
            "note": (res.get("error") or "").replace("\n", " ")[:300],
            "corpus_sha": csha,
        }
        rows.append(row)
        acc = row["text_accuracy"]
        print(f" {row['status']}, accuracy {'-' if acc is None else f'{acc:.3f}'}, "
              f"{row['pages_per_second'] and round(row['pages_per_second'],2)} pages/s")

    os.makedirs(os.path.dirname(args.results), exist_ok=True)
    new_file = not os.path.exists(args.results)
    with open(args.results, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new_file:
            w.writeheader()
        for row in rows:
            w.writerow({k: ("" if row[k] is None else
                            (f"{row[k]:.4f}" if isinstance(row[k], float) else row[k]))
                        for k in COLUMNS})
    print(f"appended {len(rows)} rows to {os.path.relpath(args.results, ROOT)}")

    if not args.skip_site:
        from index import chart, site
        chart.build(args.results, args.site)
        site.build(args.results, args.site, manifest, ROOT)
        print(f"rebuilt chart and site in {os.path.relpath(args.site, ROOT)}")


if __name__ == "__main__":
    main()
