"""Build the one-page site from results.csv."""
import csv
import html
import os
from datetime import datetime, timezone

ORDER = ["pymupdf", "pdftotext", "pdfplumber", "pypdf", "docling"]
REPO = "https://github.com/adhirajdevtiwari/pdf-parser-index"


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ("text_accuracy", "word_recall", "reading_order",
                  "reading_order_coverage", "pages_per_second", "peak_rss_mb"):
            r[k] = float(r[k]) if r.get(k) not in (None, "") else None
    return rows


def latest_per_parser(rows):
    out = {}
    for r in rows:
        cur = out.get(r["parser"])
        if cur is None or r["run_at"] > cur["run_at"]:
            out[r["parser"]] = r
    return out


def previous_per_parser(rows):
    by = {}
    for r in rows:
        by.setdefault(r["parser"], []).append(r)
    out = {}
    for p, rs in by.items():
        rs.sort(key=lambda r: r["run_at"])
        if len(rs) >= 2:
            out[p] = rs[-2]
    return out


def pct(v, digits=3):
    return "–" if v is None else f"{v:.{digits}f}"


def fmt_delta(cur, prev, key, scale=100, suffix="pp", digits=1):
    a, b = cur.get(key), (prev or {}).get(key)
    if a is None or b is None:
        return "–"
    d = (a - b) * scale
    if abs(d) < 10 ** (-digits):
        return "no change"
    return f"{d:+.{digits}f}{suffix}"


def fmt_speed_delta(cur, prev):
    a, b = cur.get("pages_per_second"), (prev or {}).get("pages_per_second")
    if a is None or b is None or not b:
        return "–"
    d = (a / b - 1) * 100
    if abs(d) < 0.5:
        return "no change"
    return f"{d:+.0f}%"


def build(results_path, site_dir, manifest, root=None):
    rows = load(results_path)
    cur = latest_per_parser(rows)
    prev = previous_per_parser(rows)
    parsers = [p for p in ORDER if p in cur] + sorted(set(cur) - set(ORDER))
    latest_run = max(r["run_at"] for r in rows)
    runs = len({r["run_id"] for r in rows})
    pages = manifest["total_pages"]
    docs = manifest["documents"]

    def row_html(p):
        r = cur[p]
        pv = prev.get(p)
        ver = html.escape(r["parser_version"])
        if pv and pv["parser_version"] != r["parser_version"]:
            ver = f"{html.escape(pv['parser_version'])} → <b>{ver}</b>"
        status = r["status"]
        note = html.escape(r["note"] or "")
        return f"""      <tr>
        <td class="name">{html.escape(p)}</td>
        <td class="num">{ver}</td>
        <td class="num">{pct(r['text_accuracy'])}</td>
        <td class="num small">{fmt_delta(r, pv, 'text_accuracy')}</td>
        <td class="num">{pct(r['word_recall'])}</td>
        <td class="num">{pct(r['reading_order'])}</td>
        <td class="num">{pct(r['pages_per_second'], 2)}</td>
        <td class="num small">{fmt_speed_delta(r, pv)}</td>
        <td class="num">{'' if r['peak_rss_mb'] is None else f"{r['peak_rss_mb']:.0f} MB"}</td>
        <td class="num {'warn' if status != 'ok' else ''}">{html.escape(status)}</td>
      </tr>"""

    def change_html(p):
        r, pv = cur[p], prev.get(p)
        if not pv:
            return None
        bits = []
        if pv["parser_version"] != r["parser_version"]:
            bits.append(f"version {html.escape(pv['parser_version'])} → {html.escape(r['parser_version'])}")
        d = fmt_delta(r, pv, "text_accuracy")
        if d != "–":
            bits.append(f"text accuracy {d}")
        d = fmt_delta(r, pv, "reading_order")
        if d != "–":
            bits.append(f"reading order {d}")
        d = fmt_speed_delta(r, pv)
        if d != "–":
            bits.append(f"speed {d}")
        if r["status"] != pv["status"]:
            bits.append(f"status {html.escape(pv['status'])} → {html.escape(r['status'])}")
        return f"<li><b>{html.escape(p)}</b>: {', '.join(bits) if bits else 'no material change'}</li>"

    changes = [c for c in (change_html(p) for p in parsers) if c]
    if not changes:
        changes = ["<li>This is the first recorded run, so there is nothing to compare against yet.</li>"]

    corpus_rows = "\n".join(
        f"""      <tr><td>{html.escape(d['id'])}</td><td>{html.escape(d['document_type'])}</td>
        <td class="num">{d['pages']}</td><td class="num small">{html.escape(d['category'])}</td></tr>"""
        for d in docs)

    failed = [p for p in parsers if cur[p]["status"] != "ok"]
    failed_html = ""
    if failed:
        items = "".join(f"<li><b>{html.escape(p)}</b>: {html.escape(cur[p]['note'] or 'failed')}</li>"
                        for p in failed)
        failed_html = f"""<h2>Failures in the latest run</h2>
    <ul class="changes">{items}</ul>"""

    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PDF Parser Index</title>
<meta name="description" content="How well free, CPU-only PDF parsers read the same pinned corpus, measured every 15 days.">
<style>
  :root {{ --ink:#16181d; --muted:#5c6270; --line:#e3e5ea; --bg:#ffffff; --warn:#a3231c; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
         font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif; }}
  main {{ max-width: 960px; margin: 0 auto; padding: 56px 24px 80px; }}
  h1 {{ font-size: 34px; line-height:1.15; margin:0 0 10px; letter-spacing:-0.02em; }}
  h2 {{ font-size: 19px; margin: 44px 0 12px; letter-spacing:-0.01em; }}
  p.lede {{ font-size: 18px; color:var(--muted); margin: 0 0 18px; max-width: 46em; }}
  .meta {{ font-size: 13px; color:var(--muted); font-family: ui-monospace,SFMono-Regular,Menlo,monospace; }}
  table {{ width:100%; border-collapse: collapse; margin: 14px 0 6px; font-size: 14px; }}
  th, td {{ text-align:left; padding: 9px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }}
  th {{ font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); font-weight:600; }}
  td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  td.name {{ font-weight: 600; }}
  td.small, .small {{ font-size: 12px; color: var(--muted); }}
  td.warn {{ color: var(--warn); font-weight:600; }}
  img.chart {{ width:100%; height:auto; margin: 8px 0 4px; border:1px solid var(--line); border-radius: 6px; }}
  ul.changes {{ margin: 6px 0 0; padding-left: 20px; }}
  ul.changes li {{ margin: 4px 0; }}
  code {{ font-family: ui-monospace,SFMono-Regular,Menlo,monospace; font-size: 13px;
          background:#f5f6f8; padding: 1px 5px; border-radius: 4px; }}
  a {{ color: #0b57a4; }}
  footer {{ margin-top: 56px; padding-top: 18px; border-top: 1px solid var(--line);
            font-size: 13px; color: var(--muted); }}
  .note {{ background:#f7f8fa; border-left: 3px solid #c9ccd4; padding: 12px 16px; margin: 16px 0;
           font-size: 14px; color:#33363d; }}
</style>
</head>
<body>
<main>
  <h1>PDF Parser Index</h1>
  <p class="lede">How well five free, CPU-only PDF parsers read the same {pages} pages,
  measured the same way every 15 days. Same documents, same ground truth, latest versions each time.</p>
  <p class="meta">Last run {html.escape(latest_run.replace('Z', ''))} UTC &nbsp;·&nbsp; run {runs} recorded &nbsp;·&nbsp;
  corpus {html.escape(manifest.get('corpus_version', 1) and str(manifest.get('corpus_version', 1)))} ({html.escape(cur[parsers[0]]['corpus_sha'])}) &nbsp;·&nbsp;
  {len(docs)} documents, {pages} pages</p>

  <h2>Latest run</h2>
  <table>
    <thead>
      <tr>
        <th>Parser</th><th class="num">Version</th><th class="num">Text accuracy</th><th class="num">Δ</th>
        <th class="num">Word recall</th><th class="num">Reading order</th>
        <th class="num">Pages/s</th><th class="num">Δ speed</th><th class="num">Peak RSS</th><th class="num">Status</th>
      </tr>
    </thead>
    <tbody>
{chr(10).join(row_html(p) for p in parsers)}
    </tbody>
  </table>
  <p class="small">Δ columns compare with the previous recorded run. Text accuracy and reading order deltas are
  percentage points of the metric itself.</p>

  {failed_html}

  <h2>History</h2>
  <img class="chart" src="chart.png?v={html.escape(latest_run.replace(':', ''))}" alt="Text accuracy, reading order and pages per second for each parser over time">
  <p class="small">The chart is regenerated from <code>results/results.csv</code> on every run. Rows are appended, never
  rewritten, so the history is the raw record.</p>

  <h2>What changed since the last run</h2>
  <ul class="changes">
    {chr(10).join(changes)}
  </ul>

  <h2>How it is measured</h2>
  <p>Each parser reads every document in full and its plain text is compared with a ground truth built from the
  same document's HTML rendering, which comes from the same LaTeX source as the PDF but never passes through a PDF
  parser. Every run uses the same pinned corpus (PDFs verified by SHA-256) and the same ground truth.</p>
  <ul class="changes">
    <li><b>Text accuracy</b>: for each ground-truth block (paragraph, heading, caption, table row), find it in the
    parser's output and score how much of it survived, words only. Blocks that cannot be found score zero. Weighted
    by block length, then by document length. Ignores block order, so it measures "did the text come out".</li>
    <li><b>Word recall</b>: share of the ground truth's words that appear anywhere in the output.</li>
    <li><b>Reading order</b>: Kendall tau between the ground truth's block order and the position each block
    actually landed at. 1 is perfect, 0 is no relationship, negative is scrambled. Coverage is reported in the CSV.</li>
    <li><b>Pages per second</b>: wall time of the parse loop, model loading included, over pages parsed.</li>
    <li><b>Peak RSS</b>: the parser process's own peak resident memory.</li>
  </ul>
  <p class="small">Parser settings are the library defaults: <code>pdftotext file out.txt</code> (poppler),
  PyMuPDF <code>page.get_text()</code>, pypdf <code>page.extract_text()</code>, pdfplumber
  <code>page.extract_text()</code>, Docling <code>DocumentConverter().convert()</code> then
  <code>export_to_text()</code>.</p>

  <h2>Corpus</h2>
  <table>
    <thead><tr><th>Document</th><th>Type</th><th class="num">Pages</th><th class="num">Category</th></tr></thead>
    <tbody>
{corpus_rows}
    </tbody>
  </table>

  <h2>What this does not tell you</h2>
  <div class="note">
  <p>The corpus is arXiv preprints: born-digital, LaTeX-set, mostly two-column academic papers. Scans, invoices,
  forms, newspapers and handwritten pages are not represented, and parsers that cannot OCR are not penalised for it
  here.</p>
  <p>The ground truth is weaker than human annotation. Math, tables and float placement are rendered differently in
  HTML and PDF, so a couple of points of error are structural and constant across parsers. Read the numbers as a
  comparison between parsers and between runs, not as an absolute quality score.</p>
  </div>

  <footer>
    Code, corpus manifest and raw results:
    <a href="{REPO}">{REPO.replace('https://', '')}</a> ·
    <a href="{REPO}/blob/main/results/results.csv">results.csv</a><br>
    Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC by <code>index/site.py</code>.
  </footer>
</main>
</body>
</html>
"""
    update_readme(results_path, root or os.path.dirname(os.path.abspath(site_dir)))
    os.makedirs(site_dir, exist_ok=True)
    path = os.path.join(site_dir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    return path


# --- README numbers block -------------------------------------------------

MARK_START = "<!-- numbers:start -->"
MARK_END = "<!-- numbers:end -->"


def next_scheduled_run(now=None):
    """The workflow runs on the 1st and 16th at 06:00 UTC."""
    now = now or datetime.now(timezone.utc)
    for month_offset in (0, 1, 2):
        year = now.year + (now.month - 1 + month_offset) // 12
        month = (now.month - 1 + month_offset) % 12 + 1
        for day in (1, 16):
            when = datetime(year, month, day, 6, 0, tzinfo=timezone.utc)
            if when > now:
                return when
    return None


def update_readme(results_path, root):
    rows = load(results_path)
    cur = latest_per_parser(rows)
    prev = previous_per_parser(rows)
    parsers = [p for p in ORDER if p in cur] + sorted(set(cur) - set(ORDER))
    latest_run = max(r["run_at"] for r in rows)
    nxt = next_scheduled_run()
    lines = [
        f"Last run **{latest_run.replace('Z', '')} UTC**, {len({r['run_id'] for r in rows})} run(s) recorded, "
        f"{len(rows)} rows in `results/results.csv`.",
        "",
        "| Parser | Version | Text accuracy | Word recall | Reading order | Pages/s | Peak RSS | Status |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for p in parsers:
        r, pv = cur[p], prev.get(p)
        ver = r["parser_version"]
        if pv and pv["parser_version"] != ver:
            ver = f"{pv['parser_version']} → {ver}"
        acc = pct(r["text_accuracy"])
        if pv and r["text_accuracy"] is not None and pv["text_accuracy"] is not None:
            acc += f" ({fmt_delta(r, pv, 'text_accuracy')})"
        speed = pct(r["pages_per_second"], 2)
        rss = "–" if r["peak_rss_mb"] is None else f"{r['peak_rss_mb']:.0f} MB"
        lines.append(f"| {p} | {ver} | {acc} | {pct(r['word_recall'])} | "
                     f"{pct(r['reading_order'])} | {speed} | {rss} | {r['status']} |")
    if nxt:
        lines += ["", f"Next scheduled run: **{nxt.strftime('%Y-%m-%d %H:%M')} UTC**."]
    block = MARK_START + "\n" + "\n".join(lines) + "\n" + MARK_END

    path = os.path.join(root, "README.md")
    text = open(path, encoding="utf-8").read()
    if MARK_START in text and MARK_END in text:
        head = text.split(MARK_START)[0]
        tail = text.split(MARK_END, 1)[1]
        text = head + block + tail
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path
