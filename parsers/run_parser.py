#!/usr/bin/env python3
"""Run one PDF parser over the corpus in a separate process.

Each parser gets its own process so its memory peak is its own and a crash or
a missing dependency cannot take the whole run down. Writes JSON to --out:

  {parser, version, status, error, docs: {id: text}, seconds, peak_rss_mb}
"""
import argparse
import importlib.metadata as md
import json
import os
import resource
import subprocess
import sys
import tempfile
import time


def version_of(dist):
    try:
        return md.version(dist)
    except Exception:  # noqa: BLE001
        return "unknown"


def run_pdftotext(path):
    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as f:
        out = f.name
    try:
        subprocess.run(["pdftotext", path, out], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(out, encoding="utf-8", errors="replace") as f:
            return f.read()
    finally:
        os.unlink(out)


def run_pymupdf(path):
    import pymupdf
    doc = pymupdf.open(path)
    try:
        return "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()


def run_pypdf(path):
    from pypdf import PdfReader
    reader = PdfReader(path)
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def run_pdfplumber(path):
    import pdfplumber
    parts = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
    return "\n".join(parts)


def run_docling(path):
    from docling.document_converter import DocumentConverter
    conv = DocumentConverter()
    res = conv.convert(path)
    doc = res.document
    if hasattr(doc, "export_to_text"):
        return doc.export_to_text()
    return doc.export_to_markdown()


PARSERS = {
    "pdftotext": {"fn": run_pdftotext, "dist": None, "bin": "pdftotext", "module": None},
    "pymupdf": {"fn": run_pymupdf, "dist": "pymupdf", "module": "pymupdf"},
    "pypdf": {"fn": run_pypdf, "dist": "pypdf", "module": "pypdf"},
    "pdfplumber": {"fn": run_pdfplumber, "dist": "pdfplumber", "module": "pdfplumber"},
    "docling": {"fn": run_docling, "dist": "docling", "module": "docling.document_converter"},
}


def binary_version(exe):
    try:
        p = subprocess.run([exe, "-v"], capture_output=True, text=True)
        line = (p.stderr or p.stdout or "").strip().splitlines()
        return line[0].replace("pdftotext version ", "").strip() if line else "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parser", required=True, choices=sorted(PARSERS))
    ap.add_argument("--pdf-dir", required=True)
    ap.add_argument("--docs", required=True, help="comma-separated document ids")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    spec = PARSERS[args.parser]
    result = {"parser": args.parser, "version": "unknown", "status": "ok",
              "error": None, "docs": {}, "seconds": 0.0, "peak_rss_mb": None}

    try:
        if spec["dist"]:
            result["version"] = version_of(spec["dist"])
        else:
            result["version"] = binary_version(spec["bin"])
        # import once, outside the timed loop: the numbers should measure
        # parsing, not library loading
        if spec["module"]:
            __import__(spec["module"])
    except Exception as e:  # noqa: BLE001
        result["status"] = "failed"
        result["error"] = f"{type(e).__name__}: {e}"
        json.dump(result, open(args.out, "w"))
        return

    started = time.time()
    errors = []
    for doc_id in args.docs.split(","):
        path = os.path.join(args.pdf_dir, doc_id + ".pdf")
        try:
            result["docs"][doc_id] = spec["fn"](path)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{doc_id}: {type(e).__name__}: {e}")
            result["docs"][doc_id] = None
    result["seconds"] = time.time() - started

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    child = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    result["peak_rss_mb"] = round(max(rss, child) / 1024.0, 1)

    if errors and all(v is None for v in result["docs"].values()):
        result["status"] = "failed"
        result["error"] = "; ".join(errors)[:500]
    elif errors:
        result["status"] = "partial"
        result["error"] = "; ".join(errors)[:500]

    json.dump(result, open(args.out, "w"))


if __name__ == "__main__":
    main()
