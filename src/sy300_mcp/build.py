"""Build an SY-300 patch from a description: offline into raw blocks, validated by the map, then
written to the TEMPORARY patch (what plays; keep it with sy300_store).

spec = {
  "base": "empty" | "temporary" | <User n>,           # what to start from (default "empty": a clean pass-through)
  "name": "BIG SAW",
  "Common": {"Tempo": 120, "Level": 100, "OSC Assign": "A123/B", "Direct Level": 0, ...},
  "OSC1": {"OSC SW": "ON", "Waveform": "SAW", "Pitch": 0, "Detune": 6, "Filter Type": "LPF", "Filter Cutoff": 60, ...},
  "OSC2": {...}, "OSC3": {...},                       # an OSC not listed keeps the base (EMPTY: OSC2 / 3 off)
  "FX1": {"FX TYPE": "CHORUS", "FX SW": "ON", "Rate": 40, "Depth": 50},   # parameters of the chosen type, no prefix
  "Synth/Fx Chain": {"Chain1": "SPLIT", ...},         # optional
  "assigns": [{"source": "CTL1", "slot": 1, "target": "OSC1 Pitch", "min": 0, "max": -12, "mode": "TOGGLE"},
              {"source": "MIDI CC", "slot": 1, "cc": "CC#20", "target": "Common Direct Level", "min": 0, "max": 200}]
}
Values are as the unit displays them (sy300_patch shows them); every value is range-checked by the map.
"""
from __future__ import annotations

from sy300_mcp.memory_map import (PATCH_BLOCKS, add7, assign_target, block_address, patch_base, target_number)
from sy300_mcp.roland import build_dt1, to_bytes4
from sy300_mcp.writes import DEVICE_ID, DT1_CHUNK, MODEL_ID, WriteGateError, edit_raw, empty_patch, encode

BLOCK_ORDER = ["Common", "Synth/Fx Chain", "OSC Common", "OSC1", "OSC2", "OSC3", "FX1", "FX2", "FX3", "FX4"]


def _assign_changes(a: dict) -> list[tuple[str, str, object]]:
    src = a.get("source", "CTL1").upper()
    i = int(a.get("slot", 1))
    if src not in ("CTL1", "CTL2", "CTL3", "CTL4", "CTL5", "EXP", "MIDI CC"):
        raise WriteGateError(f"assign source {src}: CTL1-5, EXP or MIDI CC")
    n = target_number(a["target"])
    _, tp = assign_target(n)
    ch = [("CTL", f"{src} Assign Switch {i}", "ON"), ("CTL", f"{src} Assign Target {i}", n)]
    if src.startswith("CTL"):  # only CTL1-5 have PRESET / MANUAL
        ch.append(("CTL", f"{src} Assign Preset/Manual {i}", "MANUAL"))
    if "mode" in a:
        ch.append(("CTL", f"{src} Source Mode {i}", a["mode"]))
    if src == "MIDI CC":
        ch.append(("CTL", f"MIDI CC Source Number {i}", a.get("cc", "CC#1")))
    for k in ("min", "max"):
        if k in a and tp is not None:
            ch.append(("CTL", f"{src} Assign Target {k.capitalize()} {i}", encode(tp, a[k])))
    return ch


# a neutral oscillator: what every OSC named in a spec starts from when building from "empty" (no leftovers of the
# base patch: filter bypassed, no envelope / LFO / sequencer, pitch / detune 0, centre, full level, full range)
NEUTRAL_OSC = {"OSC SW": "ON", "Pitch": 0, "Pitch Fine": 0, "Detune": 0, "Sharpness": 0, "Pitch Env Attack": 0,
               "Pitch Env Depth": 0, "Filter Type": "BYPASS", "Filter Resonance": 0, "Filter Env Attack": 0,
               "Filter Env Depth": 0, "AMP Env Attack": 0, "AMP Level": 100, "AMP Pan": "CENTER",
               "LFO Off/On 1": "OFF", "LFO Off/On 2": "OFF", "SEQ Sw": "OFF", "Input Range Lower": "A0",
               "Input Range Upper": "E6", "PWM Env Attack": 0, "PWM Env Depth": 0}


def build_raw(spec: dict, base: dict[str, bytes]) -> dict[str, bytes]:
    from_empty = spec.get("base", "empty") == "empty"
    raw = empty_patch(base) if from_empty else dict(base)
    changes: list[tuple[str, str, object]] = []
    if from_empty:
        for n in (1, 2, 3):
            if spec.get(f"OSC{n}"):
                changes += [(f"OSC{n}", k, v) for k, v in NEUTRAL_OSC.items()]
    if spec.get("name"):
        changes.append(("Common", "Patch Name", spec["name"]))
    for blk in BLOCK_ORDER:
        params = spec.get(blk) or {}
        if blk.startswith("FX") and "FX TYPE" in params:  # the type first: the other names are that type's
            changes.append((blk, "FX TYPE", params["FX TYPE"]))
        changes += [(blk, k, v) for k, v in params.items() if not (blk.startswith("FX") and k == "FX TYPE")]
    for a in spec.get("assigns", []):
        changes += _assign_changes(a)
    return edit_raw(raw, changes)


def write_temporary(dev, raw: dict[str, bytes]) -> list[str]:
    """Write the blocks that differ into the temporary patch, chunked, each verified by read-back."""
    cur = dev.patch_raw(0)
    base = patch_base(0)
    written = []
    for label, _, third in PATCH_BLOCKS:
        b = raw.get(label)
        if b is None or cur.get(label) == b:
            continue
        start = block_address(base, third)
        for off in range(0, len(b), DT1_CHUNK):
            dev.t.write(build_dt1(MODEL_ID, to_bytes4(add7(start, off)), b[off:off + DT1_CHUNK], DEVICE_ID))
        if dev.read(start, len(b)) != b:
            raise WriteGateError(f"temporary {label}: read-back differs")
        written.append(label)
    return written
