#!/usr/bin/env python3
"""One-off: turn each document's arXiv HTML rendering into plain-text ground truth.

The PDF and the HTML are two renderings of the same LaTeX source, so the HTML
is independent of every PDF parser being measured. Output is committed, so
every run scores against exactly the same text.

Writes corpus/ground_truth/<id>.txt (reading-order text) and
corpus/ground_truth/<id>.paragraphs.json (block texts used for the
reading-order metric).
"""
import hashlib
import json
import os
import re
import sys
import time
import urllib.request

from bs4 import BeautifulSoup

UA = "pdf-parser-index/1.0 (+https://github.com/adhirajdevtiwari/pdf-parser-index)"
HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, "manifest.json")
GT = os.path.join(HERE, "ground_truth")

DROP_TAGS = ["script", "style", "nav", "footer", "header", "button", "svg"]
DROP_CLASS = re.compile(r"ltx_TOC|ltx_navigation|ltx_page_logo|ar5iv|ltx_role_navigation")


def clean(text):
    text = re.sub(r"[\u200b\u00ad]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def fetch(url):
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            if i == 2:
                raise
            time.sleep(3)


def blocks(html):
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(DROP_TAGS):
        tag.decompose()
    for tag in soup.find_all(class_=DROP_CLASS):
        tag.decompose()
    # LaTeX source annotation would otherwise leak into the text as \frac{...}
    for tag in soup.find_all("annotation"):
        tag.decompose()
    root = soup.find("article") or soup.body or soup

    linear = []   # (kind, text) in document order; kind is 'block' or 'table'
    anchors = []  # only block text: what the reading-order metric can use
    seen = set()
    for el in root.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "figcaption", "li", "tr"]):
        if el.name == "li" and "ltx_bibitem" not in " ".join(el.get("class") or []):
            continue
        if el.name == "tr":
            cells = [clean(c.get_text(" ")) for c in el.find_all(["td", "th"])]
            text = clean(" ".join(c for c in cells if c))
            if text:
                linear.append(("table", text))
            continue
        if el.name != "tr" and el.find_parent("table") is not None:
            continue  # already covered by its row
        text = clean(el.get_text(" "))
        if not text or text in seen:
            continue
        seen.add(text)
        linear.append(("block", text))
        anchors.append(text)
    return linear, anchors


def main():
    os.makedirs(GT, exist_ok=True)
    manifest = json.load(open(MANIFEST))
    for doc in manifest["documents"]:
        html = fetch(doc["url_html"])
        linear, anchors = blocks(html)
        full = "\n\n".join(t for _, t in linear) + "\n"
        base = os.path.join(GT, doc["id"])
        open(base + ".txt", "w", encoding="utf-8").write(full)
        json.dump({"blocks": [{"text": t, "kind": k} for k, t in linear]},
                  open(base + ".json", "w", encoding="utf-8"), ensure_ascii=False)
        doc["gt_sha256"] = hashlib.sha256(full.encode()).hexdigest()
        doc["gt_chars"] = len(full)
        doc["gt_blocks"] = len(linear)
        print(f"{doc['id']}: {len(full):>7} chars  {len(anchors):>4} blocks", flush=True)
        time.sleep(1)
    json.dump(manifest, open(MANIFEST, "w"), indent=2)


if __name__ == "__main__":
    main()
