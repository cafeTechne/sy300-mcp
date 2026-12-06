"""MIDI as the SY-300 handles it (CC audit 2026-12-02, from SY-300_MIDI_Imple_e02): the implementation as data, the
CCs a patch listens to (its six MIDI CC assigns, and the system's when CTL is set to system) and the CCs the unit
sends (SYSTEM MIDI CTL1-5 / EXP Out), CC plans for a controller. Nothing is sent: the server talks SysEx only."""
from __future__ import annotations

IMPLEMENTATION = {
    "channel": "RX CHANNEL / TX CHANNEL 1-16 (SYSTEM: MIDI SETTING); OMNI ON receives every channel",
    "notes_pitch_bend_aftertouch": "not used (the SY-300 tracks the guitar's audio)",
    "cc": {
        "0": "Bank Select MSB, sent and received: 0 = U01-U99, 1 = P01-P70 (with the program change)",
        "32": "Bank Select LSB, sent and received, always 0",
        "1-31": "received: the source of a patch's MIDI CC assigns (SOURCE NUMBER CC#n, 6 per patch + 6 system); "
                "sent: when CTL1-5 / EXP are operated, on the CC numbers set in SYSTEM: MIDI CTL1-5 OUT / EXP OUT",
        "64-95": "as 1-31",
    },
    "program_change": "received 0-127 (0-98 = U01-U99, bank 1: P01-P70; MAP SELECT FIX, or PROG: the PROGRAM CHANGE "
                      "MAP); sent 0-98 on patch change when PC OUT is ON",
    "system_exclusive": "published (this server's memory map), model id 00 00 00 13",
    "clock": "sent at all times at the SY-300's tempo (CLOCK OUT); received with Start / Continue / Stop when SYNC "
             "CLOCK is AUTO, MIDI (AUTO) or USB (AUTO): note-value rates follow it",
    "active_sensing": "sent and received (MIDI OFFLINE after 400 ms of silence)",
    "not_used": "mode messages, Reset All Controllers, All Notes Off, System Reset",
}

CC_LIST = [f"CC#{n}" for n in range(1, 32)] + [f"CC#{n}" for n in range(64, 96)]


def source_cc(v) -> str | None:
    """MIDI CC Source Number (1-63) -> "CC#n": 1-31 = CC#1-31, 32-63 = CC#64-95 (the document's display list starts
    with OFF, which the 1-63 range does not hold)."""
    if isinstance(v, int) and 1 <= v <= 63:
        return CC_LIST[v - 1]
    return None


def _assign_rows(ctl: dict, prefix: str) -> list[dict]:
    from sy300_mcp.memory_map import assign_target, display
    out = []
    for i in range(1, 7):
        if ctl.get(f"{prefix}MIDI CC Assign Switch {i}") != "ON":
            continue
        raw_cc = ctl.get(f"{prefix}MIDI CC Source Number {i}")
        cc = source_cc(raw_cc) if isinstance(raw_cc, int) else raw_cc
        tg = ctl.get(f"{prefix}MIDI CC Assign Target {i}")
        lab, tp = assign_target(tg) if isinstance(tg, int) else (str(tg), None)
        mn, mx = ctl.get(f"{prefix}MIDI CC Assign Target Min {i}"), ctl.get(f"{prefix}MIDI CC Assign Target Max {i}")
        if tp is not None and isinstance(mn, int):
            mn, mx = display(tp, mn), display(tp, mx)
        out.append({"assign": i, "cc": cc, "target": lab, "range": (mn, mx),
                    "mode": ctl.get(f"{prefix}MIDI CC Source Mode {i}")})
    return out


def patch_midi_map(patch_ctl: dict, system_common: dict | None = None, system_ctl: dict | None = None) -> dict:
    listens = _assign_rows(patch_ctl, "")
    if system_ctl:
        listens += [dict(r, scope="system") for r in _assign_rows(system_ctl, "")]
    sends = []
    if system_common:
        for src in ("CTL1", "CTL2", "CTL3", "CTL4", "CTL5", "EXP"):
            v = system_common.get(f"MIDI {src} Out")
            if v and v != "OFF":
                sends.append({"controller": src, "cc": v})
    return {"listens": listens, "sends": sends}


def cc_plan(cc: int, steps: list[float], channel: int = 2) -> list[dict]:
    if not (1 <= cc <= 31 or 64 <= cc <= 95):
        raise ValueError("assignable CCs are 1-31 and 64-95")
    return [{"fraction": f, "cc": cc, "value": max(0, min(127, round(f * 127))),
             "bytes": bytes([0xB0 | (channel - 1), cc, max(0, min(127, round(f * 127)))]).hex(" ")} for f in steps]
