"""SY-300 MCP server: the BOSS SY-300 over USB MIDI, decoded by the published address map (SY-300 MIDI
Implementation, extracted to data/memory_map.json by tools/extract_map.py). Reads freely; writes only the temporary
patch, or User patches listed as scratch, behind a backup + confirm-token gate."""
from __future__ import annotations

from pathlib import Path

from fastmcp import FastMCP

mcp = FastMCP("sy300-mcp")
NOTES = Path(__file__).resolve().parents[2] / "docs" / "notes.md"
BLOCK_NAMES = "Common, CTL, Synth/Fx Chain, OSC Common, OSC1, OSC2, OSC3, FX1, FX2, FX3, FX4"


def _dev():
    from sy300_mcp.device import SY300
    return SY300()


@mcp.tool()
def sy300_about() -> dict:
    """What this server knows about the SY-300 (SysEx facts and how they were found). Offline."""
    return {"unit": "BOSS SY-300 Guitar Synthesizer", "status": "reads (patches, explain, compare, find, system, MIDI, rig checks, backups) + gated writes (temporary patch, scratch stores)",
            "notes": NOTES.read_text(encoding="utf-8") if NOTES.exists() else ""}


@mcp.tool()
def sy300_get_identity() -> dict:
    """Identify the SY-300 on its USB MIDI port (universal identity request; read-only)."""
    d = _dev()
    i = d.identity()
    return {"port": d.t.port, "device_id": f"{i.device_id:02X}h", "family_code": f"{i.family_code:04X}h",
            "model_id": i.model_id.hex(" ")}


@mcp.tool()
def sy300_current_patch() -> dict:
    """The patch playing now: number (1-169 as the document counts) and the temporary patch's name. Read-only."""
    d = _dev()
    return {**d.current_patch_number(), "name": d.patch_name(0)}


@mcp.tool()
def sy300_list_patches() -> dict:
    """Names of User 1-99. Read-only, about 25 s."""
    return {"patches": _dev().patch_names()}


@mcp.tool()
def sy300_patch(patch: int = 0, blocks: str = "", all_fx_types: bool = False) -> dict:
    """A patch decoded (0 = the temporary patch, what is playing; 1-99 = User 1-99). blocks: comma list of
    Common, CTL, Synth/Fx Chain, OSC Common, OSC1, OSC2, OSC3, FX1, FX2, FX3, FX4 (default all but CTL). FX blocks
    show the selected type's settings unless all_fx_types. Values as the unit displays them. Read-only."""
    want = [b.strip() for b in blocks.split(",") if b.strip()] or [b for b in BLOCK_NAMES.split(", ") if b != "CTL"]
    return {"patch": "temporary" if patch == 0 else f"U{patch:02d}", "blocks": _dev().patch(patch, want, all_fx_types)}


@mcp.tool()
def sy300_system(blocks: str = "Common") -> dict:
    """SYSTEM settings: blocks = comma list of Common (inputs, outputs, MIDI, quick knobs), CTL (system assigns,
    SYSTEM / PATCH per slot), PCMAP, SYSTEMP (SY-300 on / off, USB audio routing, BLENDER, assign presets) or one of
    BLENDER / ASSIGNPRESET. Read-only."""
    d = _dev()
    want = [b.strip() for b in blocks.split(",") if b.strip()]
    out = {"system": d.system([b for b in want if b in ("Common", "CTL", "PCMAP")])}
    sp = [b for b in want if b in ("SYSTEMP", "BLENDER", "ASSIGNPRESET")]
    if sp:
        out["systemp"] = d.systemp(["Common", "BLENDER", "ASSIGNPRESET"] if "SYSTEMP" in sp else sp)
        if "BLENDER" in out["systemp"]:
            from sy300_mcp.controls import blender
            out["blender"] = blender(out["systemp"]["BLENDER"])
    if "Common" in out["system"]:
        from sy300_mcp.controls import quick_knobs
        out["quick_knobs"] = quick_knobs(out["system"]["Common"])
    return out


@mcp.tool()
def sy300_controls(patch: int = 0) -> dict:
    """How the controllers act on a patch: for each CTL1-5 / EXP / MIDI CC assign slot, whether the patch's or the
    system's assign is used (System CTL "SYSTEM PATCH"), its target and range, PRESET functions named (SYSTEMP), and
    CTL2 / CTL3 as PATCH DOWN / UP. Read-only."""
    from sy300_mcp.controls import effective_controls
    d = _dev()
    return {"patch": patch, **effective_controls(d.patch(patch, ["CTL"])["CTL"], d.system(["CTL"])["CTL"],
                                                 d.systemp(["ASSIGNPRESET"])["ASSIGNPRESET"])}


@mcp.tool()
def sy300_backup(first: int = 1, last: int = 99) -> dict:
    """Back up User first..last (raw blocks) to ~/.local/share/sy300-mcp/backups/<time>/. Read-only on the unit."""
    from sy300_mcp.backup import backup_patches
    out = backup_patches(_dev(), range(first, last + 1))
    return {"backup": out.name, "path": str(out)}


@mcp.tool()
def sy300_backups() -> dict:
    """List SY-300 backups. Offline."""
    from sy300_mcp.backup import list_backups
    return {"backups": list_backups()}


@mcp.tool()
def sy300_explain(patch: int = 0) -> dict:
    """A patch in words: oscillators (waveform, pitch, filter, LFOs, sequencer, note range), mixers, chain order,
    FX1-4 and the CTL / EXP assigns. 0 = the temporary patch (playing now), 1-99 = User n. Read-only."""
    from sy300_mcp.explain import explain
    d = _dev()
    return explain(d.patch(patch), d.system(["CTL"])["CTL"], d.systemp(["ASSIGNPRESET"])["ASSIGNPRESET"])


@mcp.tool()
def sy300_compare(a: int = 0, b: int = 0, backup: str = "") -> dict:
    """Decoded differences between patches a and b (0 = temporary), or patch a on the unit and in a backup."""
    from sy300_mcp.backup import load_backup_patch
    from sy300_mcp.catalog import decode_raw, diff
    d = _dev()
    pa = decode_raw(d.patch_raw(a))
    pb = decode_raw(load_backup_patch(backup, a)) if backup else decode_raw(d.patch_raw(b))
    return {"a": a, "b": f"backup {backup}" if backup else b, "differences": diff(pa, pb)}


@mcp.tool()
def sy300_find(query: str = "", backup: str = "") -> dict:
    """Search User 1-99 in a backup (default: the newest) offline: every word of `query` must occur in the patch
    name, an enabled OSC waveform, an FX type that is on, or "seq" (sequencer on). Empty query lists all."""
    from sy300_mcp.backup import list_backups, load_backup_patch
    from sy300_mcp.catalog import decode_raw, features, matches
    bks = list_backups()
    if not bks:
        return {"error": "no backup yet: run sy300_backup"}
    full = [b for b in bks if b["patches"] == 99]  # the store gate's one-patch backups are newer: skip them
    bk = backup or (full or bks)[-1]["backup"]
    hits = []
    for n in range(1, 100):
        try:
            f = features(decode_raw(load_backup_patch(bk, n)))
        except FileNotFoundError:
            continue
        if matches(f, query):
            hits.append({"patch": f"U{n:02d}", **f})
    return {"backup": bk, "query": query, "matches": hits}


@mcp.tool()
def sy300_midi() -> dict:
    """SYSTEM MIDI settings (RX / TX channel, OMNI, sync clock, MAP SELECT, PC OUT, CC outs, clock out, thru) and the
    program change map entries that differ from "PC n = patch n". Read-only."""
    from sy300_mcp.rig import midi_summary
    s = _dev().system(["Common", "PCMAP"])
    return midi_summary(s["Common"], s["PCMAP"])


@mcp.tool()
def sy300_rig_check(role: str = "midi", patch: int = 0, rx_channel: int = 1, loop_mode: str = "NORMAL",
                    chain_downstream: bool = False) -> dict:
    """Is the SY-300 set up for its role in a rig? role "loop" (in a host processor's effects loop: output level, mono
    out, the patch's direct level; loop_mode "NORMAL" = loop in series, "DIRECT MIX" = in parallel) or "midi"
    (switched by program changes from a controller on rx_channel: OMNI, PC OUT, MAP, sync clock; chain_downstream=True
    when another unit hangs off the SY-300's MIDI OUT). ok / warn / info with the menu to fix; nothing is written."""
    from sy300_mcp.rig import check
    d = _dev()
    sysc = d.system(["Common"])["Common"]
    pc = d.patch(patch, ["Common"])["Common"] if role == "loop" else None
    return {"role": role, "checks": check(sysc, role, pc, rx_channel, loop_mode, chain_downstream)}


@mcp.tool()
def sy300_pc_plan(songs: list[dict], rx_channel: int = 1, map_select: str = "FIX") -> dict:
    """Set-list plan: songs = [{"song", "sy300": "U05", "controller": "A1" (optional label)}] -> the program change
    (channel, PC#, raw bytes) a MIDI controller must send to select each SY-300 patch. Offline; nothing is sent."""
    from sy300_mcp.rig import pc_plan
    return {"plan": pc_plan(songs, rx_channel, map_select)}


@mcp.tool()
def sy300_set(block: str, parameter: str, value: str) -> dict:
    """Change one parameter of the TEMPORARY patch (playing now; a patch change discards it): block = Common, CTL,
    Synth/Fx Chain, OSC Common, OSC1-3, FX1-4; parameter = its name as sy300_patch shows it (FX names without the
    type prefix); value as displayed ("2.5s", "HALL1", 120). Range-checked, read back."""
    from sy300_mcp.writes import set_param
    return set_param(_dev(), block, parameter, value)


@mcp.tool()
def sy300_store(patch: int, source: str = "temporary", source_patch: int = 0, confirm: str = "") -> dict:
    """Store a whole patch into User `patch` (scratch patches only: profile.json "scratch_patches"). source
    "temporary" (as it plays now) or a backup name (+ source_patch). First call: backup + confirm_token; second call
    with confirm=<token>: write, verified block by block."""
    from sy300_mcp.backup import load_backup_patch
    from sy300_mcp.writes import store_patch
    d = _dev()
    blocks = d.patch_raw(0) if source == "temporary" else load_backup_patch(source, source_patch or patch)
    return store_patch(d, patch, blocks, confirm)


@mcp.tool()
def sy300_midi_implementation() -> dict:
    """Every MIDI message the SY-300 sends / receives (its MIDI Implementation): channels, all CCs (0, 32, 1-31,
    64-95), program change and bank, SysEx, clock with start / stop, active sensing. Offline."""
    from sy300_mcp.midi import IMPLEMENTATION
    return IMPLEMENTATION


@mcp.tool()
def sy300_midi_map(patch: int = 0, backup: str = "", all_patches: bool = False) -> dict:
    """Which CCs a patch listens to (its six MIDI CC assigns: CC#, target, range) and which CCs the unit sends (SYSTEM
    MIDI CTL1-5 / EXP OUT). patch 0 = temporary, 1-99 = User n (or from `backup`); all_patches=True: a CC usage table
    over the newest full backup (offline)."""
    from sy300_mcp.backup import list_backups, load_backup_patch
    from sy300_mcp.catalog import decode_raw
    from sy300_mcp.midi import patch_midi_map
    if all_patches:
        full = [b for b in list_backups() if b["patches"] == 99]
        bk = backup or full[-1]["backup"]
        table = {}
        for n in range(1, 100):
            p = decode_raw(load_backup_patch(bk, n))
            for r in patch_midi_map(p["CTL"])["listens"]:
                table.setdefault(f"{r['cc']} in", []).append(f"U{n:02d} {p['Common']['Patch Name']}: {r['target']}")
        return {"backup": bk, "cc_usage": table or "no patch listens to a CC"}
    if backup:
        p = decode_raw(load_backup_patch(backup, patch))
        return {"patch": p["Common"]["Patch Name"], **patch_midi_map(p["CTL"])}
    d = _dev()
    p = d.patch(patch, ["Common", "CTL"])
    sysd = d.system(["Common", "CTL"])
    return {"patch": p["Common"]["Patch Name"], **patch_midi_map(p["CTL"], sysd["Common"], sysd["CTL"])}


@mcp.tool()
def sy300_cc_plan(cc: int, steps: list[float], channel: int = 1) -> dict:
    """CC messages a MIDI controller (a pedal board, another processor's patch MIDI) sends on `channel` to drive an
    SY-300 MIDI CC assign with SOURCE NUMBER CC#cc to fractions of its MIN..MAX (0.0 = MIN, 1.0 = MAX). Plan only."""
    from sy300_mcp.midi import cc_plan
    return {"channel": channel, "messages": cc_plan(cc, steps, channel)}


@mcp.tool()
def sy300_rename(patch: int, name: str, confirm: str = "") -> dict:
    """Rename a patch: 0 = the temporary patch (no gate; kept only when stored); 1-99 = a scratch User patch through
    the store gates (first call: backup + confirm_token; second call with confirm writes and verifies)."""
    from sy300_mcp.writes import rename_temporary, store_patch, with_name
    d = _dev()
    if patch == 0:
        return rename_temporary(d, name)
    return store_patch(d, patch, with_name(d.patch_raw(patch), name), confirm)


@mcp.tool()
def sy300_copy(source: int, destination: int, backup: str = "", confirm: str = "") -> dict:
    """Copy patch `source` (0 = temporary, 1-99 = User n on the unit, or that patch in `backup`) into scratch patch
    `destination` through the store gates (backup + confirm token, verified)."""
    from sy300_mcp.backup import load_backup_patch
    from sy300_mcp.writes import store_patch
    d = _dev()
    raw = load_backup_patch(backup, source) if backup else d.patch_raw(source)
    return store_patch(d, destination, raw, confirm)


@mcp.tool()
def sy300_init(patch: int, confirm: str = "") -> dict:
    """Reset a scratch patch to EMPTY (a clean pass-through: OSC1 INPUT, FX / assigns off) through the store gates."""
    from sy300_mcp.writes import empty_patch, store_patch
    d = _dev()
    return store_patch(d, patch, empty_patch(d.patch_raw(patch)), confirm)


@mcp.tool()
def sy300_build(spec: dict, write: bool = False) -> dict:
    """Build a patch from a description (see sy300_mcp/build.py: name, Common, OSC1-3, FX1-4 with FX TYPE and that
    type's parameters, chain, assigns by target name such as "OSC1 Filter Cutoff"). base "empty" (default: a clean
    start, OSCs named in the spec from neutral), "temporary", or a User number. write=False returns the patch in words
    without sending anything; write=True writes it into the TEMPORARY patch (verified), to keep with sy300_store."""
    from sy300_mcp.build import build_raw, write_temporary
    from sy300_mcp.catalog import decode_raw
    from sy300_mcp.explain import explain
    d = _dev()
    b = spec.get("base", "empty")
    base = d.patch_raw(int(b)) if isinstance(b, int) or str(b).isdigit() else d.patch_raw(0)
    raw = build_raw(spec, base)
    out = {"patch": explain(decode_raw(raw))}
    if write:
        out["written_blocks"] = write_temporary(d, raw)
        out["next"] = "listen; keep it with sy300_store(<scratch patch>, 'temporary') (+ confirm)"
    return out


@mcp.tool()
def sy300_loop_setup(layout: str = "C", write: bool = False) -> dict:
    """The SY-300 patch settings for an effects-loop layout in a host processor (A: the host sends the treble strings,
    B: the bass strings, C: parallel colour, D: split rig with its own amp), applied on top of the
    temporary patch: preview (write=False) or written to the temporary patch (write=True). Also run
    sy300_rig_check("loop") for the SYSTEM side (OUTPUT SELECT LINE, mono MAIN R)."""
    from sy300_mcp.rig import loop_spec
    spec = loop_spec(layout)
    what = spec.pop("_what")
    out = sy300_build.fn(spec, write) if hasattr(sy300_build, "fn") else sy300_build(spec, write)
    return {"layout": layout.upper(), "what": what, "settings": spec["Common"], **out}


@mcp.tool()
def sy300_read(address: str, size: int = 16) -> dict:
    """Raw RQ1 read at an address such as '20 00 00 00'. Read-only."""
    from sy300_mcp.roland import from_bytes4
    data = _dev().read(from_bytes4(bytes(int(x, 16) for x in address.split())), size)
    return {"address": address.upper(), "bytes": data.hex(" ").upper()}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
