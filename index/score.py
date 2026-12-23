"""Metrics: text accuracy, word recall, reading order.

Each metric compares one parser's plain text for one document with that
document's ground truth. The ground truth is a list of blocks (paragraphs,
headings, captions, table rows) in reading order.

text_accuracy   for each ground-truth block, find it in the parser's output and
                score how much of it survived (words only; layout, punctuation
                and block order ignored). Blocks that cannot be found count as
                zero. Weighted by block length. This answers "did the parser
                get the text", not "did it keep the order".
word_recall     share of the ground truth's word occurrences present anywhere
                in the output. Cheap sanity check on text_accuracy.
reading_order   Kendall tau between ground-truth block order and the position
                each block actually landed at. 1 = perfect order, 0 = no
                relationship, negative = scrambled. Coverage says how many
                blocks could be located at all.
"""
import re
import unicodedata

from rapidfuzz import fuzz

K = 5        # k-gram length used to locate a block in the output
STEP = 4     # try every STEP-th k-gram of a block before giving up
SLACK = 0.3  # window padding, as a share of block length


def normalize(text):
    text = unicodedata.normalize("NFKC", text)
    text = (text.replace("\u00ad", "").replace("\u200b", "")
                .replace("\ufb01", "fi").replace("\ufb02", "fl"))
    # join words hyphenated across a line break: "informa-\ntion" -> "information"
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def words(text):
    return re.findall(r"[0-9A-Za-z]+", text)


def _gram_index(tokens, k):
    idx = {}
    for i in range(len(tokens) - k + 1):
        key = " ".join(tokens[i:i + k])
        if key not in idx:
            idx[key] = i
    return idx


def _locate(block_tokens, indexes):
    """Locate a block by the longest of its k-grams that also occurs in the output."""
    n = len(block_tokens)
    for k in range(min(K, n), 1, -1):
        index = indexes[k]
        step = STEP if k == K else 1
        for start in range(0, n - k + 1, step):
            pos = index.get(" ".join(block_tokens[start:start + k]))
            if pos is not None:
                return pos - start, start
    return None


def _tau_b(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    n0 = n * (n - 1) / 2
    conc = disc = 0
    for i in range(n):
        for j in range(i + 1, n):
            s = (xs[i] - xs[j]) * (ys[i] - ys[j])
            if s > 0:
                conc += 1
            elif s < 0:
                disc += 1
    n1 = sum(t * (t - 1) / 2 for t in _tie_counts(xs))
    n2 = sum(t * (t - 1) / 2 for t in _tie_counts(ys))
    denom = ((n0 - n1) * (n0 - n2)) ** 0.5
    return None if denom == 0 else (conc - disc) / denom


def _tie_counts(vals):
    counts = {}
    for v in vals:
        counts[v] = counts.get(v, 0) + 1
    return list(counts.values())


def score_document(gt_blocks, out_text):
    """gt_blocks: list of block strings. out_text: one parser's raw text."""
    out_norm = normalize(out_text)
    out_tokens = words(out_norm)
    indexes = {k: _gram_index(out_tokens, k) for k in (5, 4, 3, 2)}

    # word offsets -> character offsets, so windows can be cut on the raw text
    char_of = []
    pos = 0
    for m in re.finditer(r"[0-9A-Za-z]+", out_norm):
        char_of.append(m.start())
    char_of.append(len(out_norm))

    total_w = 0.0
    got = 0.0
    considered = 0
    located = []
    for i, block in enumerate(gt_blocks):
        bt = words(block)
        if not bt:
            continue
        weight = len(bt)
        total_w += weight
        considered += 1
        hit = _locate(bt, indexes)
        if hit is None:
            continue
        tok_start, _ = hit
        tok_start = max(0, tok_start)
        pad = int(weight * SLACK) + 3
        lo = char_of[min(tok_start, len(char_of) - 1)]
        hi_tok = min(tok_start + weight + pad, len(out_tokens))
        hi = char_of[hi_tok] if hi_tok < len(char_of) else len(out_norm)
        lo = char_of[max(0, tok_start - pad)]
        window = out_norm[lo:hi]
        if not window:
            continue
        sim = fuzz.partial_ratio_alignment(normalize(block), window).score / 100.0
        got += weight * sim
        located.append((i, tok_start))

    accuracy = (got / total_w) if total_w else None

    gt_all = " ".join(gt_blocks)
    g = words(gt_all)
    pool = {}
    for w in out_tokens:
        pool[w] = pool.get(w, 0) + 1
    hitn = 0
    for w in g:
        c = pool.get(w, 0)
        if c > 0:
            pool[w] = c - 1
            hitn += 1
    recall = hitn / len(g) if g else None

    xs = [i for i, _ in located]
    ys = [p for _, p in located]
    tau = _tau_b(xs, ys)
    coverage = len(located) / considered if considered else None
    return {
        "text_accuracy": accuracy,
        "word_recall": recall,
        "reading_order": tau,
        "reading_order_coverage": coverage,
    }
