#!/usr/bin/env python3
"""Turn a Roland / BOSS PDF manual into column-ordered text that an LLM can read.

`pdftotext -layout` keeps tables aligned but runs side-by-side columns together on one line; plain `pdftotext`
keeps reading order but tears tables apart. This finds each page's column gutters (vertical strips that no word
crosses, ignoring a few full-width headings) and runs `pdftotext -layout` on each column separately.

    python3 tools/manual_text.py manual.pdf [out.txt]     (default: next to the PDF, same name, .txt)
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

WORD = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"')
PAGE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">')
MIN_GUTTER = 6       # points of empty strip between columns
MIN_COLUMN = 0.2     # share of the page width: narrower slices are table cells, not page columns
CROSSING = 2         # words allowed across a gutter (a heading or label that spans columns)


def gutters(words: list[tuple[float, float, float, float]], width: float) -> list[float]:
    """x positions (strip centres) that split the page into columns: the widest empty vertical strips that leave
    every column at least MIN_COLUMN of the page wide."""
    if not words:
        return []
    hits = [0] * (int(width) + 2)
    for x0, _, x1, _ in words:
        for x in range(max(0, int(x0)), min(int(width), int(x1)) + 1):
            hits[x] += 1
    left = min(int(w[0]) for w in words)
    right = min(int(width), max(int(w[2]) for w in words))
    runs, start = [], None
    for x in range(left, right + 1):
        if hits[x] <= CROSSING:
            start = x if start is None else start
        else:
            if start is not None and x - start >= MIN_GUTTER:
                runs.append((x - start, (start + x) / 2))
            start = None
    cuts: list[float] = []
    for _, c in sorted(runs, reverse=True):
        edges = sorted([left, right, *cuts, c])
        if min(b - a for a, b in zip(edges, edges[1:])) >= MIN_COLUMN * width:
            cuts.append(c)
    return sorted(cuts)


def is_table(pdf: Path, n: int) -> bool:
    """A page drawn as a ruled table: a quarter of its lines carry '|' cell borders."""
    text = subprocess.run(["pdftotext", "-layout", "-f", str(n), "-l", str(n), str(pdf), "-"],
                          capture_output=True, text=True, check=True).stdout
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return bool(lines) and sum("|" in ln for ln in lines) >= len(lines) / 4


def convert(pdf: Path) -> str:
    bbox = subprocess.run(["pdftotext", "-bbox", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    pages = bbox.split("<page ")[1:]
    out = []
    for n, page in enumerate(pages, 1):
        w, h = map(float, PAGE.search("<page " + page).groups())
        words = [tuple(map(float, m)) for m in WORD.findall(page)]
        xs = [0.0] + gutters(words, w) + [w]
        if len(xs) > 2 and is_table(pdf, n):
            xs = [0.0, w]  # ruled tables (MIDI address maps) stay whole: a split would part addresses from names
        out.append(f"\n===== page {n} =====\n")
        for i in range(len(xs) - 1):
            x0, x1 = xs[i], xs[i + 1]
            # widen to the end of any word that starts in this column (labels that cross a gutter stay whole)
            x1 = max([x1] + [wx1 for wx0, _, wx1, _ in words if x0 <= wx0 < x1])
            text = subprocess.run(["pdftotext", "-layout", "-f", str(n), "-l", str(n), "-x", str(int(x0)), "-y", "0",
                                   "-W", str(int(x1 - x0) + 1), "-H", str(int(h) + 1), str(pdf), "-"],
                                  capture_output=True, text=True, check=True).stdout
            text = re.sub(r"[ \t]+\n", "\n", text.replace("\f", ""))
            text = re.sub(r"\n{3,}", "\n\n", text).strip("\n")
            if text.strip():
                if len(xs) > 2:
                    out.append(f"--- column {i + 1} ---\n")
                out.append(text + "\n")
    return "".join(out)


def main() -> None:
    pdf = Path(sys.argv[1])
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else pdf.with_suffix(".txt")
    dest.write_text(convert(pdf))
    print(dest)


if __name__ == "__main__":
    main()
