"""A SY-300 patch in words, from the decoded blocks (device.patch / memory_map)."""
from __future__ import annotations

from sy300_mcp.memory_map import active_fx

FX_KEYS = ["Type", "Mode", "Rate", "Depth", "Time", "Delay Time", "Reverb Time", "Feedback", "Effect Level",
           "Direct Level", "Drive", "Sustain", "Level"]


def _num(v):
    try:
        return float(str(v).rstrip("ms").rstrip("s").rstrip("dB"))
    except ValueError:
        return None


def osc_line(n: int, o: dict) -> str | None:
    if o.get("OSC SW") != "ON":
        return None
    w = o.get("Waveform")
    parts = [f"OSC{n}: {w}"]
    if w == "INPUT":
        parts[0] += " (the guitar signal itself, shaped by the filter / amp)"
    pitch, fine, det = o.get("Pitch"), o.get("Pitch Fine"), o.get("Detune")
    if pitch not in (0, None) or fine not in (0, None):
        parts.append(f"pitch {pitch:+} st" + (f" {fine:+} cents" if fine else "") if isinstance(pitch, int) else f"pitch {pitch}")
    if det:
        parts.append(f"detune {det}")
    ft = o.get("Filter Type")
    if ft and ft != "BYPASS":
        parts.append(f"filter {ft} {o.get('Filter Slope')} cutoff {o.get('Filter Cutoff')} res {o.get('Filter Resonance')}"
                     + (f", env depth {o['Filter Env Depth']}" if o.get("Filter Env Depth") else ""))
    if o.get("AMP Env Attack"):
        parts.append(f"amp attack {o['AMP Env Attack']}")
    parts.append(f"level {o.get('AMP Level')} pan {o.get('AMP Pan')}")
    for i in (1, 2):
        if o.get(f"LFO Off/On {i}") == "ON" and any(o.get(f"LFO {k} Depth {i}") for k in ("Pitch", "Filter", "Amp", "PWM")):
            dep = ", ".join(f"{k.lower()} {o[f'LFO {k} Depth {i}']}" for k in ("Pitch", "Filter", "Amp", "PWM")
                            if o.get(f"LFO {k} Depth {i}"))
            parts.append(f"LFO{i} {o.get(f'LFO Waveform {i}')} rate {o.get(f'LFO Rate {i}')} -> {dep}")
    if o.get("SEQ Sw") == "ON":
        steps = [o.get(f"SEQ Step{s}") for s in range(1, 17)]
        parts.append(f"sequencer rate {o.get('SEQ Rate')} depth {o.get('SEQ Depth')} length {o.get('SEQ Loop Length')} "
                     f"steps {steps}")
    lo, hi = o.get("Input Range Lower"), o.get("Input Range Upper")
    if lo is not None and hi is not None:
        parts.append(f"plays notes {lo}..{hi}")
    return "; ".join(str(p) for p in parts)


def fx_line(n: int, fx: dict) -> str | None:
    a = active_fx(fx) if "FX TYPE" in fx and len(fx) > 30 else fx
    if a.get("FX SW") != "ON":
        return None
    keys = [f"{k} {a[k]}" for k in FX_KEYS if k in a]
    extra = [f"{k} {v}" for k, v in a.items() if k not in ("FX SW", "FX TYPE") and k not in FX_KEYS][:4]
    return f"FX{n}: {a.get('FX TYPE')} (" + ", ".join(keys + extra) + ")"


# The 12 chain slots always hold FX1-4, SUBOUT and 7 SPLIT markers (all 99 user patches); the markers cut the chain into
# 8 segments = the manual's signal-flow nodes; confirmed on the unit's SYNTH/FX screen 2026-12-02 (U12: CMP / REV / PAN
# on the top path CH.A, CH.B dotted and empty, REV after the OSC MIXER, THRU/RTN into the OUTPUT MIXER, SUB then MAIN).
CHAIN_SEGMENTS = ["OSC1", "OSC2", "OSC3", "CH.A (OSC assigner A)", "CH.B (OSC assigner B)",
                  "after the OSC mixer (synth)", "THRU/RETURN", "after the output mixer (main)"]


def chain_segments(chain: dict) -> list[tuple[str, list[str]]]:
    seq = [chain.get(f"Chain{i}") for i in range(1, 13)]
    segs: list[list[str]] = [[]]
    for b in seq:
        if b == "SPLIT":
            segs.append([])
        elif b:
            segs[-1].append(b)
    return list(zip(CHAIN_SEGMENTS, segs)) if len(segs) == 8 else [("chain", [b for b in seq if b and b != "SPLIT"])]


def chain_line(chain: dict) -> str:
    parts = [f"{name}: {' -> '.join(blocks)}" for name, blocks in chain_segments(chain) if blocks]
    return "signal flow: " + "; ".join(parts)


def ctl_lines(ctl: dict) -> list[str]:
    out = []
    for src in ("CTL1", "CTL2", "CTL3", "CTL4", "CTL5", "EXP"):
        for i in range(1, 7):
            if ctl.get(f"{src} Assign Switch {i}") != "ON":
                continue
            if ctl.get(f"{src} Assign Preset/Manual {i}") == "PRESET":
                out.append(f"{src} assign {i}: a preset function (SYSTEMP assign preset)")
            else:
                from sy300_mcp.memory_map import assign_target, display
                tg = ctl.get(f"{src} Assign Target {i}")
                lab, tp = assign_target(tg) if isinstance(tg, int) else (str(tg), None)
                mn, mx = ctl.get(f"{src} Assign Target Min {i}"), ctl.get(f"{src} Assign Target Max {i}")
                if tp is not None:
                    mn, mx = display(tp, mn), display(tp, mx)
                out.append(f"{src} assign {i}: {lab} {mn} -> {mx} ({ctl.get(f'{src} Source Mode {i}')})")
    from sy300_mcp.midi import _assign_rows
    for r in _assign_rows(ctl, ""):
        out.append(f"MIDI {r['cc']} assign {r['assign']}: {r['target']} {r['range'][0]} -> {r['range'][1]} ({r['mode']})")
    return out


def explain(p: dict, system_ctl: dict | None = None, assign_preset: dict | None = None) -> dict:
    c = p.get("Common", {})
    lines = [f"\"{c.get('Patch Name')}\": level {c.get('Level')}, tempo {c.get('Tempo')} BPM"]
    oscs = [osc_line(n, p[f"OSC{n}"]) for n in (1, 2, 3) if f"OSC{n}" in p]
    oscs = [o for o in oscs if o]
    lines.append(f"{len(oscs)} oscillator(s) on" + (":" if oscs else ""))
    lines += ["  " + o for o in oscs]
    oc = p.get("OSC Common", {})
    links = [k for k, v in oc.items() if v == "ON"]
    if links:
        lines.append("  oscillator links: " + ", ".join(links))
    lines.append(f"OSC mixer: assign {c.get('OSC Assign')}, balance {c.get('OSC Mixer Balance')}; output mixer: "
                 f"synth {c.get('OUTPUT Mixer Synth Level')} / return {c.get('OUTPUT Mixer Return Level')}, "
                 f"direct (dry guitar) {c.get('Direct Level')}")
    if "Synth/Fx Chain" in p:
        lines.append(chain_line(p["Synth/Fx Chain"]))
    fxs = [fx_line(n, p[f"FX{n}"]) for n in (1, 2, 3, 4) if f"FX{n}" in p]
    lines += [f for f in fxs if f] or ["no FX on"]
    if "CTL" in p:
        from sy300_mcp.controls import control_lines, effective_controls
        cl = control_lines(effective_controls(p["CTL"], system_ctl, assign_preset))
        lines += cl or ["no CTL / EXP / MIDI CC assigns on"]
    return {"patch": c.get("Patch Name"), "summary": lines}
