#!/usr/bin/env python3
"""Download the corpus PDFs and check them against the hashes in manifest.json.

The PDFs are not committed: they are fetched from the source on every run and
verified by SHA-256, so the corpus is pinned without redistributing anything.
"""
import hashlib
import json
import os
import sys
import time
import urllib.request

UA = "pdf-parser-index/1.0 (+https://github.com/adhirajdevtiwari/pdf-parser-index)"
HERE = os.path.dirname(os.path.abspath(__file__))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_one(doc, pdf_dir, tries=4):
    path = os.path.join(pdf_dir, doc["id"] + ".pdf")
    if os.path.exists(path) and sha256(path) == doc["sha256"]:
        return path, "cached"
    for i in range(tries):
        try:
            req = urllib.request.Request(doc["url_pdf"], headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            digest = hashlib.sha256(data).hexdigest()
            if digest != doc["sha256"]:
                raise RuntimeError(f"hash mismatch: manifest {doc['sha256'][:12]} got {digest[:12]}")
            with open(path, "wb") as f:
                f.write(data)
            return path, "downloaded"
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            print(f"  retry {doc['id']}: {e}", file=sys.stderr)
            time.sleep(3 + 3 * i)


def fetch_all(pdf_dir=None, quiet=False):
    manifest = json.load(open(os.path.join(HERE, "manifest.json")))
    pdf_dir = pdf_dir or os.path.join(HERE, "pdfs")
    os.makedirs(pdf_dir, exist_ok=True)
    out = {}
    for doc in manifest["documents"]:
        path, how = fetch_one(doc, pdf_dir)
        out[doc["id"]] = path
        if not quiet:
            print(f"  {doc['id']}: {how}", flush=True)
    return manifest, out


if __name__ == "__main__":
    m, _ = fetch_all()
    print(f"{len(m['documents'])} PDFs ready, {m['total_pages']} pages")
