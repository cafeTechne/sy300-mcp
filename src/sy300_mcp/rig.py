"""The SY-300 in a larger rig: MIDI settings, readiness checks per role, program change plans.

Roles:
- "loop": in a host processor's effects loop (host SEND -> SY-300 INPUT, MAIN OUT R (MONO) -> host RETURN), line
  level. The host supplies the dry guitar; the SY-300 returns synth.
- "midi": switched by program changes from a MIDI controller or another processor over 5-pin MIDI (or a MIDI thru box
  feeding several units on their own channels). chain_downstream=True checks a chain where another unit hangs off the
  SY-300's MIDI OUT.
Checks report "ok" / "warn" / "info" with the SY-300 menu to change it; nothing is written.
"""
from __future__ import annotations

MIDI_KEYS = ["MIDI Rx Channel", "MIDI Omni Mode", "MIDI Tx Channel", "MIDI Sync Clock", "MIDI MAP Select",
             "MIDI Program Change Output", "MIDI CTL1 Out", "MIDI CTL2 Out", "MIDI CTL3 Out", "MIDI CTL4 Out",
             "MIDI CTL5 Out", "MIDI EXP Out", "MIDI Clock Out", "MIDI Input Thru", "MIDI USB Input Thru"]


def midi_summary(system_common: dict, pcmap: dict | None = None) -> dict:
    out = {k: system_common.get(k) for k in MIDI_KEYS}
    if pcmap and system_common.get("MIDI MAP Select") != "PROG":
        out["program_map_changes"] = "not used: MAP SELECT is FIX (program n selects patch n)"
    elif pcmap:
        # only programs that do not select their "own" patch are interesting
        moved = {}
        for k, v in pcmap.items():
            n = int(k.rsplit("#", 1)[1]) if "#" in k else None
            bank = k.split("BANK")[1].split()[0] if "BANK" in k else "0"
            own = f"U{n:02d}" if n and n <= 99 else (f"P{n - 99:02d}" if n else None)
            if bank != "0" or v != own:
                moved[k.replace("MIDI Program Map ", "")] = v
        out["program_map_changes"] = moved
    return out


def _r(item, value, status, why, fix=""):
    return {"item": item, "value": value, "status": status, "why": why, **({"fix": fix} if fix else {})}


def check(system_common: dict, role: str, patch_common: dict | None = None, rx_channel: int = 1,
          loop_mode: str = "NORMAL", chain_downstream: bool = False) -> list[dict]:
    s = system_common
    out = []
    if role == "loop":
        out.append(_r("Output Select", s.get("Output Select"), "ok" if s.get("Output Select") == "LINE" else "warn",
                      "an effects-loop RETURN expects line level", "SYSTEM > OUTPUT: OUTPUT SELECT = LINE"))
        out.append(_r("Main Output Off Mode", s.get("Main Output Off Mode"), "info",
                      "what the loop returns when the SY-300 is switched off: BYPASS passes the strings through, "
                      "SYNTH OFF returns silence"))
        out.append(_r("Global EQ (main)", s.get("Main Global EQ Off/On"),
                      "ok" if s.get("Main Global EQ Off/On") == "OFF" else "info",
                      "a global EQ colours every patch returned to the host"))
        out.append(_r("Cabling", "MAIN OUTPUT R (MONO) -> host RETURN", "info",
                      "a mono RETURN is one jack: use R (MONO) alone"))
        if patch_common:
            d = patch_common.get("Direct Level")
            want = 0
            out.append(_r("Patch Direct Level", d, "ok" if d == want else "warn",
                          "the dry guitar inside the SY-300; in the loop the host supplies the dry sound "
                          f"({'DIRECT MIX' if loop_mode == 'DIRECT MIX' else 'NORMAL'} mode), so 0 avoids a doubled, "
                          "phase-shifted dry signal", "patch: OUTPUT MIXER / DIRECT LEVEL = 0"))
    elif role == "midi":
        rx = s.get("MIDI Rx Channel")
        out.append(_r("MIDI Rx Channel", rx, "ok" if rx == f"CH.{rx_channel}" else "warn",
                      f"the controller sends the SY-300's program changes on channel {rx_channel}",
                      f"SYSTEM > MIDI: RX CHANNEL = {rx_channel}"))
        out.append(_r("MIDI Omni Mode", s.get("MIDI Omni Mode"), "ok" if s.get("MIDI Omni Mode") == "OFF" else "warn",
                      "OMNI ON also follows program changes meant for other units on the same MIDI line", "SYSTEM > MIDI: OMNI = OFF"))
        pc_out = s.get("MIDI Program Change Output")
        out.append(_r("MIDI Program Change Output", pc_out, "ok" if pc_out == "OFF" else "warn",
                      "PC OUT forwards patch changes downstream and can switch other units too",
                      "SYSTEM > MIDI: PC OUT = OFF"))
        out.append(_r("MIDI MAP Select", s.get("MIDI MAP Select"), "info",
                      "FIX: program n selects patch n; PROG: the PROGRAM CHANGE MAP decides (sy300_midi shows it)"))
        sync = s.get("MIDI Sync Clock")
        out.append(_r("MIDI Sync Clock", sync, "ok" if sync in ("AUTO", "MIDI (AUTO)") else "warn",
                      "the controller's MIDI clock should drive the SY-300's synced LFOs, sequencer and delays",
                      "SYSTEM > MIDI: SYNC CLOCK = AUTO or MIDI"))
        thru = s.get("MIDI Input Thru")
        if chain_downstream:  # controller MIDI OUT -> SY-300 MIDI IN, SY-300 MIDI OUT -> next unit's MIDI IN
            out.append(_r("MIDI Input Thru", thru, "ok" if thru in ("MIDI OUT", "USB/ MIDI") else "warn",
                          "a unit hangs off the SY-300's MIDI OUT: the controller's messages must pass through",
                          "SYSTEM > MIDI: MIDI IN THRU = MIDI OUT"))
            clk = s.get("MIDI Clock Out")
            out.append(_r("MIDI Clock Out", clk, "ok" if clk == "OFF" else "warn",
                          "the controller's clock passes through; the SY-300's own clock would be a second one",
                          "SYSTEM > MIDI: CLOCK OUT = OFF"))
        else:
            out.append(_r("MIDI Input Thru", thru, "info", "only needed when a unit is chained from the SY-300"))
    else:
        raise ValueError("role: loop or midi")
    return out


def pc_plan(songs: list[dict], rx_channel: int = 1, map_select: str = "FIX") -> list[dict]:
    """songs: [{"song", "sy300": "U05" or 5, "controller": "A1" (optional)}] -> the program change per song (FIX map:
    PC n selects patch n; U01-U99 = PC 1-99, P01-P70 = PC 100-169 over banks as the PCMAP shows)."""
    out = []
    for s in songs:
        p = s["sy300"]
        n = int(str(p).lstrip("Uu")) if str(p).upper().startswith("U") or str(p).isdigit() else None
        if n is None or not 1 <= n <= 99:
            raise ValueError(f"{s.get('song')}: user patch U01-U99")
        row = {"song": s.get("song", ""), "sy300_patch": f"U{n:02d}", "pc_number": n,
               "bytes": bytes([0xC0 | (rx_channel - 1), n - 1]).hex(" "),
               "send": f"CH {rx_channel}, PC# {n}"}
        if map_select != "FIX":
            row["note"] = "MAP SELECT is PROG: check the PROGRAM CHANGE MAP (sy300_midi) for PC# -> patch"
        if s.get("controller"):
            row["controller_patch"] = s["controller"]
        out.append(row)
    return out


# Effects-loop layouts as SY-300 patch settings: the host supplies the dry guitar, so the SY-300 returns synth only
# (DIRECT LEVEL 0); in a split rig (D) the SY-300 feeds its own amp and may keep some dry guitar.
LOOP_LAYOUTS = {
    "A": {"what": "the host sends only the treble strings (1-3, e.g. from a per-string GK lane); the SY-300 replaces them (loop in series)",
          "Common": {"Direct Level": 0, "OUTPUT Mixer Balance": "S100:0R"}},
    "B": {"what": "the host sends only the bass strings (4-6); the SY-300 plays bass / sub (loop in series)",
          "Common": {"Direct Level": 0, "OUTPUT Mixer Balance": "S100:0R"}},
    "C": {"what": "parallel colour over the host's finished sound (loop in parallel, the host mixes dry + return)",
          "Common": {"Direct Level": 0}},
    "D": {"what": "split rig: the host branches the signal to the SY-300, which feeds its own amp / PA channel",
          "Common": {"Direct Level": 50}},
}


def loop_spec(layout: str) -> dict:
    lay = LOOP_LAYOUTS.get(layout.upper())
    if lay is None:
        raise ValueError("layout A, B, C or D")
    return {"base": "temporary", "Common": dict(lay["Common"]), "_what": lay["what"]}
