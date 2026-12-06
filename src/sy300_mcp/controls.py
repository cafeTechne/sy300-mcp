"""The SY-300's controllers as they act (round 2, 1.2): for every assign slot of CTL1-5, EXP and the MIDI CC assigns,
the System CTL's "SYSTEM PATCH" switch decides whether the patch's assign or the system's is used; PRESET-mode assigns
run a preset function (SYSTEMP ASSIGNPRESET: OSC1-3 SW, FX1-4 SW, OSC1-3 / ALL HOLD, BPM TAP). CTL2 / CTL3 can be PATCH
DOWN / UP instead (System CTL)."""
from __future__ import annotations

from sy300_mcp.memory_map import assign_target, display

SOURCES = ["CTL1", "CTL2", "CTL3", "CTL4", "CTL5", "EXP", "MIDI CC"]


def _row(ctl: dict, src: str, i: int) -> dict | None:
    if ctl.get(f"{src} Assign Switch {i}") != "ON":
        return None
    tg = ctl.get(f"{src} Assign Target {i}")
    lab, tp = assign_target(tg) if isinstance(tg, int) else (str(tg), None)
    mn, mx = ctl.get(f"{src} Assign Target Min {i}"), ctl.get(f"{src} Assign Target Max {i}")
    if tp is not None and isinstance(mn, int):
        mn, mx = display(tp, mn), display(tp, mx)
    row = {"target": lab, "range": (mn, mx), "mode": ctl.get(f"{src} Source Mode {i}"),
           "preset_or_manual": ctl.get(f"{src} Assign Preset/Manual {i}", "MANUAL")}
    if src == "MIDI CC":
        row["cc"] = ctl.get(f"MIDI CC Source Number {i}")
    return row


def effective_controls(patch_ctl: dict, system_ctl: dict | None = None, assign_preset: dict | None = None) -> dict:
    """{"CTL1": [{slot, scope PATCH / SYSTEM, target / preset function, range, mode}], .., "switch_roles": ..}"""
    out: dict = {}
    sysc = system_ctl or {}
    for src in SOURCES:
        rows = []
        for i in range(1, 7):
            scope = sysc.get(f"{src} SYSTEM PATCH {i}", "PATCH") if sysc else "PATCH"
            r = _row(sysc if scope == "SYSTEM" else patch_ctl, src, i)
            if r is None:
                continue
            r = {"slot": i, "scope": scope, **r}
            if r["preset_or_manual"] == "PRESET" and assign_preset:
                key = f"{'System' if scope == 'SYSTEM' else 'Patch'} {src} Assign Preset Number {i}"
                fn = next((v for k, v in assign_preset.items() if k.replace("  ", " ").rstrip() == key), None)
                r["target"] = f"preset function {fn}" if fn is not None else "preset function"
                r["range"] = ("OFF", "ON")
            rows.append(r)
        if rows:
            out[src] = rows
    if sysc:
        out["switch_roles"] = {"CTL2": sysc.get("CTL2 Down Or CTL"), "CTL3": sysc.get("CTL3 Up Or CTL"),
                               "assign_hold": sysc.get("Assign Hold Switch")}
    return out


def control_lines(eff: dict) -> list[str]:
    lines = []
    for src, rows in eff.items():
        if src == "switch_roles":
            continue
        for r in rows:
            cc = f" {r['cc']}" if r.get("cc") else ""
            lines.append(f"{src}{cc} assign {r['slot']} ({r['scope'].lower()}): {r['target']} "
                         f"{r['range'][0]} -> {r['range'][1]} ({r['mode']})")
    roles = eff.get("switch_roles")
    if roles:
        lines.append(f"CTL2 = {roles['CTL2']}, CTL3 = {roles['CTL3']}")
    return lines


PATCH_NAMES = [f"U{n:02d}" for n in range(1, 100)] + [f"P{n:02d}" for n in range(1, 71)]


def blender(b: dict) -> dict:
    """SYSTEMP BLENDER: OSC n source = patch x 3 + oscillator (0-506 over the 169 patches), Chain = the patch whose
    FX chain is used (0-168); e.g. 366 / 367 / 368 + 122 = P24's OSC1 / 2 / 3 and chain."""
    out = {}
    for n in (1, 2, 3):
        v = b.get(f"Blender OSC {n}")
        if isinstance(v, int) and 0 <= v < 3 * len(PATCH_NAMES):
            out[f"OSC{n}"] = f"{PATCH_NAMES[v // 3]} OSC{v % 3 + 1}"
    c = b.get("Blender Chain")
    if isinstance(c, int) and 0 <= c < len(PATCH_NAMES):
        out["chain"] = PATCH_NAMES[c]
    for k in ("Blender Auto Speed", "Blender History", "Blender Auto Change"):
        out[k.replace("Blender ", "").lower()] = b.get(k)
    return out


def quick_knobs(system_common: dict) -> dict:
    """SYSTEM Knob Setting1-8 (0-4095): the assign target numbering (memory_map.assign_targets)."""
    out = {}
    for n in range(1, 9):
        v = system_common.get(f"Knob Setting{n}")
        out[f"KNOB{n}"] = assign_target(v)[0] if isinstance(v, int) else v
    return out
