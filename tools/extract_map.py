#!/usr/bin/env python3
"""Extract the SY-300 parameter address map from the official MIDI Implementation (SY-300_MIDI_Imple_e02, text
form) into src/sy300_mcp/data/memory_map.json.

Rows: "| 00 11 | 0000 aaaa | 2 | Tempo (40 - 250)" followed by continuation rows holding the displayed values
("40 - 250", or a comma list for an enum). Sections: "* <Name> Parameters Offset Address".
  .venv/bin/python tools/extract_map.py [docs/manuals/SY-300_MIDI_Imple_e02.txt]
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEC = re.compile(r"^\* (.+?) Parameters Offset Address")
ROW = re.compile(r"^\|\s+([0-9A-F]{2}) ([0-9A-F]{2})\s+\|\s*([01a-z ]{9})\s*\|\s*(\d+)\s*\|\s*(.*?)\s+\((-?\d+) - (-?\d+)\)\s*(?:offset:\s*(-?\d+))?\s*$")
CONT = re.compile(r"^\|\s+\|\s+\|\s+\|\s*(.*?)\s*$")


def parse(text: str) -> dict:
    secs: dict[str, list] = {}
    cur = None
    last = None
    for line in text.splitlines():
        m = SEC.match(line)
        if m:
            cur = m.group(1).strip()
            secs[cur] = []
            last = None
            continue
        if cur is None:
            continue
        r = ROW.match(line)
        if r:
            off = (int(r.group(1), 16) << 7) | int(r.group(2), 16)
            last = {"offset": off, "size": int(r.group(4)), "bits": r.group(3).strip(), "name": r.group(5).strip(),
                    "min": int(r.group(6)), "max": int(r.group(7)), "display": ""}
            if r.group(8):
                last["value_offset"] = int(r.group(8))
            secs[cur].append(last)
            continue
        c = CONT.match(line)
        if c and last is not None and c.group(1):
            last["display"] = (last["display"] + " " + c.group(1)).strip()
    return secs


def _count(display: str) -> int | None:
    """Values a display list covers (ranges like "0 - 100" count their integers); None if not a list."""
    toks = [t.strip() for t in display.split(",") if t.strip()]
    if len(toks) < 2:
        return None
    n = 0
    for t in toks:
        m = re.match(r"^(-?\d+) - (-?\d+)$", t)
        n += int(m.group(2)) - int(m.group(1)) + 1 if m else 1
    return n


def fill_truncated(secs: dict) -> int:
    """The document cuts some long lists short (a trailing comma, then a blank row): borrow the complete list of a
    parameter with the same last two name words and the same range (e.g. every "High Cut (0 - 14)")."""
    allp = [p for ps in secs.values() for p in ps]
    fixed = 0
    for p in allp:
        need = p["max"] - p["min"] + 1
        c = _count(p["display"])
        if c is None or c >= need:
            continue
        tail = " ".join(p["name"].split()[-2:])
        donors = [q for q in allp if q is not p and q["min"] == p["min"] and q["max"] == p["max"]
                  and (" ".join(q["name"].split()[-2:]) == tail or q["name"].split()[-1] == p["name"].split()[-1]
                       or q["display"].startswith(p["display"].rstrip(", ")))
                  and _count(q["display"]) == need]
        if donors:
            p["display"] = donors[0]["display"]
            p["display_from"] = donors[0]["name"]
            fixed += 1
    return fixed


def main(argv):
    src = Path(argv[0]) if argv else ROOT / "docs/manuals/SY-300_MIDI_Imple_e02.txt"
    secs = parse(src.read_text(errors="replace"))
    print("filled truncated lists:", fill_truncated(secs))
    # the DUAL delay times (1 - 1013 = 1-1000ms + 13 note values) stop after WHL3 in the document; every complete
    # ms + note list ends "..., WHL3, 2THd, WHL"
    for ps in secs.values():
        for q in ps:
            if q["display"].rstrip().endswith("WHL3,") and q["display"].startswith("1ms"):
                q["display"] = q["display"].rstrip().rstrip(",") + ", 2THd, WHL"
                q["display_from"] = "completed (the note-value order of every full list)"
    out = ROOT / "src/sy300_mcp/data/memory_map.json"
    out.write_text(json.dumps({"source": src.name, "sections": secs}, indent=1))
    for k, v in secs.items():
        print(f"{k:32s} {len(v):4d} params, offsets 0..{max(p['offset'] + p['size'] for p in v) if v else 0}")


if __name__ == "__main__":
    main(sys.argv[1:])
