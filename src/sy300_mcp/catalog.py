"""Compare and search patches offline, from raw blocks (unit or backup)."""
from __future__ import annotations

from sy300_mcp.memory_map import PATCH_BLOCKS, active_fx, decode_block


def decode_raw(raw: dict[str, bytes], all_fx_types: bool = False) -> dict:
    out = {}
    for label, sec, _ in PATCH_BLOCKS:
        if label in raw:
            d = decode_block(sec, raw[label])
            out[label] = d if all_fx_types or not label.startswith("FX") else active_fx(d)
    return out


def diff(a: dict, b: dict) -> list[dict]:
    out = []
    for blk in [x for x, _, _ in PATCH_BLOCKS]:
        x, y = a.get(blk, {}), b.get(blk, {})
        for k in list(dict.fromkeys(list(x) + list(y))):
            if x.get(k) != y.get(k):
                out.append({"block": blk, "parameter": k, "a": x.get(k), "b": y.get(k)})
    return out


def features(p: dict) -> dict:
    """What a patch is made of, for search: enabled OSC waveforms, sequencer use, FX types that are on."""
    oscs = [p[f"OSC{n}"] for n in (1, 2, 3) if p.get(f"OSC{n}", {}).get("OSC SW") == "ON"]
    return {"name": p.get("Common", {}).get("Patch Name", ""),
            "waveforms": [o.get("Waveform") for o in oscs],
            "sequencer": any(o.get("SEQ Sw") == "ON" for o in oscs),
            "fx": [p[f"FX{n}"].get("FX TYPE") for n in (1, 2, 3, 4) if p.get(f"FX{n}", {}).get("FX SW") == "ON"],
            "tempo": p.get("Common", {}).get("Tempo")}


def matches(f: dict, query: str) -> bool:
    """query: words that must all occur (case-insensitive) in the name, a waveform, an FX type, or 'seq'."""
    hay = " ".join([f["name"], *map(str, f["waveforms"]), *map(str, f["fx"]), "seq sequencer" if f["sequencer"] else ""]).lower()
    return all(w in hay for w in query.lower().split())
