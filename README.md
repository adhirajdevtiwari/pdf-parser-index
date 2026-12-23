# PDF Parser Index

Five free, CPU-only PDF parsers read the same 47 pages, and the result is recorded every 15 days.
Same documents, same ground truth, latest library versions each time. The question is simple:
which of the free parsers actually reads a PDF well, and which release quietly makes one worse?

- **Live page:** https://adhirajdevtiwari.github.io/pdf-parser-index/
- **Raw results:** [results/results.csv](results/results.csv) — one row per parser per run, appended, never rewritten
- **Chart:** [site/chart.png](site/chart.png)

![Text accuracy, reading order and speed over time](site/chart.png)

<!-- numbers:start -->
Last run **2026-12-23T18:19:13 UTC**, 1 run(s) recorded, 5 rows in `results/results.csv`.

| Parser | Version | Text accuracy | Word recall | Reading order | Pages/s | Peak RSS | Status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| pymupdf | 2.3 | 0.918 | 0.924 | 0.951 | 240.89 | 73 MB | ok |
| pdftotext | 26.01.0 | 0.900 | 0.926 | 0.919 | 131.26 | 34 MB | ok |
| pdfplumber | 0.11.11 | 0.676 | 0.709 | 0.874 | 6.50 | 148 MB | ok |
| pypdf | 7.4.2 | 0.919 | 0.923 | 0.951 | 24.31 | 56 MB | ok |
| docling | 2.159.2 | 0.905 | 0.902 | 0.918 | 0.25 | 4360 MB | ok |

Next scheduled run: **2027-01-01 06:00 UTC**.
<!-- numbers:end -->

## The question

If you have to pull text out of PDFs and you are not paying for an API, you have a handful of
options: poppler's `pdftotext`, PyMuPDF, pypdf, pdfplumber, Docling. They disagree a lot more than
their popularity suggests, and they change under you: a release that fixes one layout can wreck
another. This repo measures them the same way, on the same documents, every 15 days, and keeps the
history so a regression has a date on it.

## What is measured

| Metric | What it means |
| --- | --- |
| **Text accuracy** | For each ground-truth block (paragraph, heading, caption, table row), find it in the parser's output and score how much of it survived, words only. Blocks that cannot be found score zero. Weighted by block length, then by document length. Ignores block order, so it answers "did the text come out". |
| **Word recall** | Share of the ground truth's word occurrences that appear anywhere in the output. Cheap cross-check on text accuracy. |
| **Reading order** | Kendall tau between the ground truth's block order and the position each block actually landed in the output. 1 = perfect order, 0 = no relationship, negative = scrambled. This is where two-column layouts break parsers. |
| **Pages per second** | Wall time of the parse loop over pages parsed. Model loading included, because you pay it too. |
| **Peak RSS** | The parser process's own peak resident memory. |

Every row also carries the parser version actually installed, so a change in the numbers can be
traced to a change in the version.

## The corpus

Six arXiv preprints, 47 pages, pinned by SHA-256 in [`corpus/manifest.json`](corpus/manifest.json).
Chosen once by [`corpus/select.py`](corpus/select.py), which takes the newest submission per category
that has an arXiv HTML rendering and is 5-9 pages long. Nothing about the corpus changes between runs:
the PDFs are re-downloaded every time and rejected if the hash does not match.

| Document | Type | Pages | Licence |
| --- | --- | --- | ---: |
| [2612.37322](https://arxiv.org/abs/2612.37322) | prose-heavy NLP paper | 7 | arXiv nonexclusive-distrib 1.0 |
| [2612.37218](https://arxiv.org/abs/2612.37218) | software engineering paper | 8 | CC BY 4.0 |
| [2612.37628](https://arxiv.org/abs/2612.37628) | vision paper, figures and dense tables | 9 | CC BY-NC-SA 4.0 |
| [2612.37282](https://arxiv.org/abs/2612.37282) | statistics paper, formulas | 9 | arXiv nonexclusive-distrib 1.0 |
| [2612.35025](https://arxiv.org/abs/2612.35025) | mathematics paper, dense math | 5 | arXiv nonexclusive-distrib 1.0 |
| [2612.36952](https://arxiv.org/abs/2612.36952) | physics paper, single-column | 9 | CC BY 4.0 |

The PDFs are not committed here. Each run downloads them from arXiv and verifies the recorded hash,
so the corpus is pinned without redistributing anyone's paper. Each paper stays under its own
licence, linked above.

### Why not OmniDocBench

OmniDocBench would be the better corpus: 1,651 human-annotated pages across academic papers, slides,
financial reports, newspapers, textbooks and handwritten notes, with text, reading order and table
annotations. Its annotations are public and fetch without a login: the 42 MB annotation file
downloads and parses fine.

What it does not ship is the source PDFs. The public dataset carries page **images** (`images/*.png`)
plus annotations; the original PDFs came from many upstream sources and are not redistributed. Three
of the five parsers here (pdftotext, pypdf, pdfplumber) cannot read a raster page at all, because they
only extract an existing text layer, so pointing them at image-only PDFs would measure nothing but
which parser bundles an OCR engine. That is a different index. So the ground truth here comes from
arXiv's own HTML rendering instead, which is weaker (see limitations) but real, and it is stated
rather than hidden.

## Method

**Ground truth.** For each document, the HTML version arXiv generates from the same LaTeX source
(`arxiv.org/html/<id>`) is parsed into an ordered list of blocks: headings, paragraphs, captions,
bibliography items, and table rows as one block per row. Math is taken as its rendered symbols. The
result is committed under [`corpus/ground_truth/`](corpus/ground_truth) and hashed into the manifest,
so every run scores against byte-identical text. The PDF and the HTML are two renderings of one
LaTeX source, so the ground truth never passes through a PDF parser.

**Parsers and their settings** are library defaults, the way you would use them:

| Parser | Version source | Call |
| --- | --- | --- |
| pdftotext (poppler) | `pdftotext -v` | `pdftotext file.pdf out.txt` |
| PyMuPDF | `pymupdf` | `page.get_text()` |
| pypdf | `pypdf` | `page.extract_text()` |
| pdfplumber | `pdfplumber` | `page.extract_text()` |
| Docling | `docling` | `DocumentConverter().convert()`, then `export_to_text()` |

Each parser runs in its own process ([`parsers/run_parser.py`](parsers/run_parser.py)) so its memory
peak is its own and one parser failing cannot take the run down. A parser that fails to install or
crash is recorded as `failed` with the reason in the `note` column; it is never dropped silently.

## Automation

[`.github/workflows/measure.yml`](.github/workflows/measure.yml) runs on the 1st and 16th of each
month at 06:00 UTC. Cron cannot express "every 15 days", so the cadence is 15 or 16 days depending on
the month. Each run:

1. installs poppler and the **latest** version of every parser (`pip install --upgrade`, nothing pinned),
2. downloads the corpus and verifies it against the manifest hashes,
3. runs every parser, scores it, and appends one row per parser to `results/results.csv`,
4. regenerates the chart, the site, and the table at the top of this README,
5. commits the result. GitHub Pages serves `site/`, so the live page updates on that commit.

Nothing but the corpus is pinned, on purpose: catching parser drift is the point. The versions are
recorded so a change is attributable.

Run it by hand:

```bash
python index/run.py                 # full run, all five parsers
python index/run.py --skip-docling  # skip the heavy one
```

Requires `poppler-utils` on PATH and `pip install -r requirements.txt`. Docling wants a few GB of RAM;
it is the reason the workflow asks for a standard GitHub runner rather than a small one.

## What this does not tell you

- **Born-digital only.** The corpus is LaTeX-set academic PDFs. Scans, invoices, forms, newspapers and
  handwritten pages are not represented, and parsers without OCR are not penalised for that here.
- **The ground truth is weaker than human annotation.** Math, tables and float placement are rendered
  differently in HTML and PDF, so a couple of points of error are structural and shared by every
  parser. Read the numbers as a comparison between parsers and between runs of the same parser, not as
  an absolute quality score.
- **Speed is machine-specific.** Absolute pages-per-second numbers come from a GitHub-hosted runner.
  They are comparable between runs of this workflow, not against your laptop.
- **One configuration per parser.** Default settings only. A parser tuned for tables will do better at
  tables than the number here suggests.
- **Run-to-run noise.** Two runs on the same versions on different machines differ slightly. Compare a
  parser against itself across runs before calling a small change a regression.

## Licence

Code in this repo: MIT. The corpus documents stay under their own licences (table above) and are not
redistributed here.
