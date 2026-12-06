"""The SY-300 parameter address map (published: SY-300 MIDI Implementation; extracted by tools/extract_map.py).

Addresses: Setup 00 00 00 00, System 10 00 00 00, Patch (Temporary) 20 00 00 00, Patch (User n) at 20 04 00 00 +
(n - 1) x 00 04 00 00 (User 99 = 23 0C 00 00), SYSTEMP 30 00 00 00. Inside a patch the blocks sit at 3-byte offsets
(Common 00 00 00, CTL 00 08 00, Synth/Fx Chain 00 10 00, OSC Common 00 18 00, OSC1-3 00 20 / 28 / 30 00,
FX1-4 00 38 / 40 / 48 / 50 00); inside a block parameters sit at 2-byte offsets (7-bit each).
Values: size 1 = the byte; size 2 / 4 = nibbles ("0000 aaaa"); "offset:N" in the document = subtract N.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "memory_map.json"

PATCH_BLOCKS = [("Common", "Patch Common", 0x00), ("CTL", "Patch CTL", 0x08),
                ("Synth/Fx Chain", "Patch Synth/Fx Chain", 0x10), ("OSC Common", "Patch Oscillator Common", 0x18),
                ("OSC1", "Patch Oscillator", 0x20), ("OSC2", "Patch Oscillator", 0x28),
                ("OSC3", "Patch Oscillator", 0x30), ("FX1", "Patch FX", 0x38), ("FX2", "Patch FX", 0x40),
                ("FX3", "Patch FX", 0x48), ("FX4", "Patch FX", 0x50)]
SYSTEM_BLOCKS = [("Common", "System Common", 0x00), ("CTL", "System CTL", 0x08), ("PCMAP", "System PCMAP", 0x10)]
# SYSTEMP (30 00 00 00): SY-300 on / off, USB audio routing, the BLENDER, and the functions behind PRESET-mode assigns
SYSTEMP_BLOCKS = [("Common", "SYSTEMP Common", 0x00), ("BLENDER", "SYSTEMP BLENDER", 0x08),
                  ("ASSIGNPRESET", "SYSTEMP ASSIGNPRESET", 0x10)]


@lru_cache(maxsize=1)
def sections() -> dict[str, list[dict]]:
    return json.loads(DATA.read_text())["sections"]


def block_size(section: str) -> int:
    ps = sections()[section]
    return max(p["offset"] + p["size"] for p in ps)


def add7(address: int, n: int) -> int:
    """address (28-bit packed 7-bit fields) + n bytes, carrying in base 128."""
    lin = 0
    for s in (21, 14, 7, 0):
        lin = lin * 128 + ((address >> s) & 0x7F)
    lin += n
    out = 0
    for s in (0, 7, 14, 21):
        out |= (lin % 128) << s
        lin //= 128
    return out


def patch_base(patch: int) -> int:
    """0 = the temporary patch (what is playing), 1-99 = User 1-99."""
    if not 0 <= patch <= 99:
        raise ValueError("patch 0 (temporary) or 1-99")
    idx = 0x20 * 128 + 4 * patch  # first two address bytes as one base-128 number
    return ((idx // 128) << 21) | ((idx % 128) << 14)


def block_address(base: int, third: int) -> int:
    return add7(base, third * 128)


def _value(raw: bytes, p: dict) -> int:
    if p["size"] == 1:
        v = raw[0]
    else:
        v = 0
        for b in raw:
            v = (v << 4) | (b & 0x0F)
    return v


_RANGE = re.compile(r"^([+-]?\d+(?:\.\d+)?)([^\d\s-]*)\s*-\s*([+-]?\d+(?:\.\d+)?)(\S*)$")


def display(p: dict, v: int):
    """The value as the unit shows it, from the document's display column (linear ranges, enum lists)."""
    if "MIDI CC Source Number" in p["name"]:  # 1-63 = CC#1-31, CC#64-95 (the listed OFF is outside the range)
        from sy300_mcp.midi import source_cc
        return source_cc(v) or v
    if p["name"].startswith("Patch Name") or "[ASCII]" in p["display"]:
        return chr(v) if 32 <= v < 127 else v
    toks = [t.strip() for t in p["display"].split(",") if t.strip()]
    idx = v - p["min"]
    special = _three_point(p, v) if len(toks) == 1 else None
    if special is not None:
        return special
    if not toks:
        return v
    m = _RANGE.match(toks[0])
    if len(toks) == 1 and m:
        lo, hi = float(m.group(1)), float(m.group(3))
        span = p["max"] - p["min"]
        if span == 0:
            return toks[0]
        x = lo + (hi - lo) * idx / span
        dec = max(len(m.group(1).split(".")[1]) if "." in m.group(1) else 0,
                  len(m.group(3).split(".")[1]) if "." in m.group(3) else 0)
        num = round(x, dec) if dec else int(round(x))
        unit = m.group(4) or m.group(2)
        return f"{num}{unit}" if unit else num
    seq = expand(toks)
    if len(seq) == 1 and len(toks) == 1:
        return v
    return seq[idx] if 0 <= idx < len(seq) else f"? (raw {v}; the document's list is cut short)"


NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_NOTE = re.compile(r"^[A-G]#?-?\d$")


def note_name(n: int) -> str:
    return f"{NOTE_NAMES[n % 12]}{n // 12 - 1}"


def _three_point(p: dict, v: int):
    """Displays the plain range parser cannot read: "L50 - CENTER - R50" (pan), "A100:0B - A100:100B - A0:100B"
    (A/B balance, 0-100 with A100:100B at 50) and note ranges like "A0 - E6" (MIDI note numbers)."""
    d = p["display"]
    if d == "L50 - CENTER - R50":
        x = v - 50
        return "CENTER" if x == 0 else (f"L{-x}" if x < 0 else f"R{x}")
    m = re.match(r"^([A-Z])100:0([A-Z]) - ([A-Z])100:100([A-Z]) - ([A-Z])0:100([A-Z])$", d)
    if m:
        a, b = m.group(1), m.group(2)
        return f"{a}100:{2 * v}{b}" if v <= 50 else f"{a}{100 - 2 * (v - 50)}:100{b}"
    parts = [t.strip() for t in d.split(" - ")]
    if len(parts) == 2 and all(_NOTE.match(t) for t in parts):
        return note_name(v)
    return None


_PRANGE = re.compile(r"^([A-Za-z#.]*)(-?\d+)([A-Za-z]*) - ([A-Za-z#.]*)(-?\d+)([A-Za-z]*)$")


def expand(toks: list[str]) -> list:
    """A display list with ranges expanded: "0 - 100" -> 0..100, "U01 - U99" -> U01..U99, "CC#1 - 31" ->
    CC#1..CC#31, "1ms - 1000ms" -> 1ms..1000ms."""
    seq: list = []
    for t in toks:
        m = _PRANGE.match(t)
        if m and not re.search(r"\d\.\d", t):
            pre, a, suf, b = m.group(1) or m.group(4), int(m.group(2)), m.group(3) or m.group(6), int(m.group(5))
            step = 1 if b >= a else -1  # "CUR, -1 - -99" (Blender History) runs downwards
            if 0 < abs(b - a) <= 2000:
                width = len(m.group(2).lstrip("-")) if m.group(2).lstrip("-").startswith("0") else 0
                for x in range(a, b + step, step):
                    seq.append(x if not pre and not suf else f"{pre}{x:0{width}d}{suf}")
                continue
        seq.append(t)
    return seq


def decode_block(section: str, data: bytes) -> dict:
    out = {}
    name_chars = []
    for p in sections()[section]:
        raw = data[p["offset"]:p["offset"] + p["size"]]
        if len(raw) < p["size"] or p["name"] == "Reserved":
            continue
        v = _value(raw, p) - p.get("value_offset", 0)
        if p["name"].startswith("Patch Name"):
            name_chars.append(chr(v) if 32 <= v < 127 else " ")
            continue
        out[p["name"]] = display(p, v + p.get("value_offset", 0)) if not p.get("value_offset") else v
    if name_chars:
        out = {"Patch Name": "".join(name_chars).rstrip(), **out}
    return out


# FX TYPE order (document) -> the parameter-name prefix of that type's settings (same order in the FX block)
FX_PREFIXES = ["Chorus", "Chorus+Delay", "Chorus+Reverb", "Compressor", "Delay", "Delay+Reverb", "EQ", "Flanger",
               "Isolator", "Limiter", "LO-FI", "OD/DS", "Pan", "Phaser", "Reverb", "Rotary", "Slicer", "Slow",
               "T.Wah", "Tremolo", "UNI-V"]


def active_fx(decoded: dict) -> dict:
    """An FX block decoded -> only FX SW, FX TYPE and the selected type's settings (prefix stripped); each FX block
    stores every type's settings at once."""
    types = [p for p in sections()["Patch FX"] if p["name"] == "FX TYPE"][0]["display"].split(", ")
    t = decoded.get("FX TYPE")
    if t not in types:
        return decoded
    pre = FX_PREFIXES[types.index(t)] + " "
    out = {"FX SW": decoded.get("FX SW"), "FX TYPE": t}
    out.update({k[len(pre):]: v for k, v in decoded.items() if k.startswith(pre)})
    return out


CONTROL_TARGETS = ["OSC1 HOLD", "OSC2 HOLD", "OSC3 HOLD", "OSC ALL HOLD", "SEQ ALL OFF/ON", "SYNC START",
                   "BLENDER EXEC"]


@lru_cache(maxsize=1)
def assign_targets() -> list[tuple[str, dict | None]]:
    """Assign TARGET number -> (label, map parameter). Not in the documents; inferred 2026-12-01 from the 159 assigns
    of the 99-patch backup (every stored min / max falls inside its parameter's range): a running index over the
    patch's parameters in map order, reserved bytes skipped: OSC1 (0-63), OSC2 (64-130) and OSC3 (131-197) with
    SYNC / RING after SHARPNESS and SEQ LINK SW after SEQ STEP16, FX1-4 (198 + 194 each), Patch Common from LEVEL
    (974-990), then the CONTROL targets (991 OSC1 HOLD ..)."""
    s = sections()
    osc = [p for p in s["Patch Oscillator"] if p["name"] != "Reserved"]
    oc = {p["name"]: p for p in s["Patch Oscillator Common"]}
    out: list[tuple[str, dict | None]] = []
    for n in (1, 2, 3):
        for p in osc:
            out.append((f"OSC{n} {p['name']}", p))
            if n > 1 and p["name"] == "Sharpness":
                out += [(f"OSC{n} Sync", oc[f"OSC Sync {n}"]), (f"OSC{n} Ring", oc[f"OSC Ring {n}"])]
            if n > 1 and p["name"] == "SEQ Step16":
                out.append((f"OSC{n} SEQ Link Sw", oc[f"OSC{n} SEQ Link Sw"]))
    fx = [p for p in s["Patch FX"] if p["name"] != "Reserved"]
    for n in (1, 2, 3, 4):
        out += [(f"FX{n} {p['name']}", p) for p in fx]
    common = [p for p in s["Patch Common"] if not p["name"].startswith("Patch Name") and p["name"] != "Reserved"]
    start = [i for i, p in enumerate(common) if p["name"] == "Level"][0]
    end = [i for i, p in enumerate(common) if p["name"] == "OUTPUT Mixer ReturnPan"][0]
    out += [(f"Common {p['name']}", p) for p in common[start:end + 1]]
    out += [(c, None) for c in CONTROL_TARGETS]
    return out


def assign_target(n: int) -> tuple[str, dict | None]:
    t = assign_targets()
    return t[n] if 0 <= n < len(t) else (f"target #{n}", None)


def target_number(label: str) -> int:
    """Reverse of assign_target: "OSC1 Pitch", "FX2 FX SW", "Common Direct Level", "OSC ALL HOLD" -> its number."""
    want = " ".join(label.split()).upper()
    for i, (lab, _) in enumerate(assign_targets()):
        if " ".join(lab.split()).upper() == want:
            return i
    raise ValueError(f"no assign target {label!r} (see memory_map.assign_targets())")
