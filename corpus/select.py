#!/usr/bin/env python3
"""One-off: pick the fixed corpus and pin it in corpus/manifest.json.

This runs by hand, once, when the corpus is created. Measurement runs never
call it: they read manifest.json and verify the PDFs against the recorded
hashes, so the corpus cannot drift.

Selection rule, applied per category in order:
  take the newest arXiv submission in that category that
    (a) has an arXiv HTML rendering (our independent ground truth), and
    (b) is between MIN_PAGES and MAX_PAGES long.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET

UA = "pdf-parser-index/1.0 (+https://github.com/adhirajdevtiwari/pdf-parser-index)"
API = "http://export.arxiv.org/api/query"
HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, "manifest.json")
STATE = os.path.join(HERE, ".select_state.json")
PDFS = os.path.join(HERE, "pdfs")

MIN_PAGES, MAX_PAGES = 5, 9
PER_CATEGORY = 1
# Field first, then what it tends to put in front of a parser.
CATEGORIES = [
    ("cs.CL", "prose-heavy NLP paper"),
    ("cs.SE", "software engineering paper, code and listings"),
    ("cs.CV", "vision paper, figures and dense tables"),
    ("cs.LG", "machine learning paper, inline math"),
    ("econ.EM", "econometrics paper, heavy notation and tables"),
    ("stat.ME", "statistics paper, formulas and numbered equations"),
    ("math.ST", "mathematics paper, dense math"),
    ("physics.soc-ph", "physics paper, single-column layout"),
]

NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def get(url, binary=False, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
                return data if binary else data.decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(3)


def candidates(cat):
    url = (f"{API}?search_query=cat:{cat}&sortBy=submittedDate&sortOrder=descending"
           f"&max_results=40")
    xml = get(url)
    root = ET.fromstring(xml)
    out = []
    for e in root.findall("a:entry", NS):
        aid = e.find("a:id", NS).text.rsplit("/abs/", 1)[-1]
        title = " ".join(e.find("a:title", NS).text.split())
        lic = e.find("arxiv:license", NS)
        out.append({
            "id": aid,
            "title": title,
            "licence": (lic.text.strip() if lic is not None and lic.text else "unknown"),
        })
    return out


def pdf_info(data):
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(data)
        path = f.name
    try:
        out = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
        m = re.search(r"^Pages:\s+(\d+)", out, re.M)
        return int(m.group(1)) if m else None
    finally:
        os.unlink(path)


def main():
    os.makedirs(PDFS, exist_ok=True)
    manifest = json.load(open(MANIFEST)) if os.path.exists(MANIFEST) else {"corpus_version": 1, "documents": []}
    state = json.load(open(STATE)) if os.path.exists(STATE) else {"done": []}
    have = {d["id"] for d in manifest["documents"]}

    for cat, kind in CATEGORIES:
        if cat in state["done"]:
            continue
        taken = 0
        try:
            cands = candidates(cat)
        except Exception as e:  # noqa: BLE001
            print(f"{cat}: candidate query failed: {e}", flush=True)
            continue
        time.sleep(2)
        for c in cands:
            if taken >= PER_CATEGORY:
                break
            if c["id"] in have:
                continue
            base = c["id"].split("v")[0]
            pdf_url = f"https://arxiv.org/pdf/{base}v1"
            html_url = f"https://arxiv.org/html/{base}v1"
            try:
                html = get(html_url)
            except Exception:  # noqa: BLE001
                continue
            if "<html" not in html.lower() or "LaTeXML" not in html:
                continue
            try:
                pdf = get(pdf_url, binary=True)
            except Exception:  # noqa: BLE001
                continue
            pages = pdf_info(pdf)
            if not pages or not (MIN_PAGES <= pages <= MAX_PAGES):
                continue
            sha = hashlib.sha256(pdf).hexdigest()
            open(os.path.join(PDFS, base + ".pdf"), "wb").write(pdf)
            manifest["documents"].append({
                "id": base,
                "title": c["title"],
                "category": cat,
                "document_type": kind,
                "licence": c["licence"],
                "url_pdf": pdf_url,
                "url_html": html_url,
                "sha256": sha,
                "pages": pages,
            })
            have.add(c["id"])
            taken += 1
            print(f"{cat}: {base} ({pages}p) {c['title'][:60]}", flush=True)
            json.dump(manifest, open(MANIFEST, "w"), indent=2)
            time.sleep(2)
        if taken:
            state["done"].append(cat)
            json.dump(state, open(STATE, "w"))

    manifest["documents"].sort(key=lambda d: (d["category"], d["id"]))
    manifest["total_pages"] = sum(d["pages"] for d in manifest["documents"])
    json.dump(manifest, open(MANIFEST, "w"), indent=2)
    print(f"\n{len(manifest['documents'])} documents, {manifest['total_pages']} pages")


if __name__ == "__main__":
    main()
