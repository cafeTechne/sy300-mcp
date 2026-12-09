"""Writes to the SY-300, behind gates.

- set_param: one parameter of the TEMPORARY patch (what is playing; a patch change discards it), by its map name and
  the value as the unit displays it ("2.5s", "HALL1", 120); range-checked by the map; read back.
- store_patch: a whole patch into User n, two calls (backup + token, then write + verify), only into patches the
  user named as scratch in ~/.local/share/sy300-mcp/profile.json {"scratch_patches": [n, ...]} (none by default).
"""
from __future__ import annotations

import json

from sy300_mcp.memory_map import (FX_PREFIXES, PATCH_BLOCKS, add7, block_address, display, patch_base,
                                  sections)
from sy300_mcp.roland import build_dt1, to_bytes4

MODEL_ID = bytes([0, 0, 0, 0x13])
DEVICE_ID = 0x10
DT1_CHUNK = 64


def chunks(label: str, length: int, limit: int = DT1_CHUNK) -> list[tuple[int, int]]:
    """(offset, size) pieces of a block for DT1, at most `limit` bytes each and never splitting a parameter: the
    unit ignores a multi-byte parameter written in two messages (CTL1 Assign Target Max 3 at bytes 62-65 was lost at
    the 64-byte boundary, 2026-12-07)."""
    from sy300_mcp.memory_map import PATCH_BLOCKS, sections
    sec = [s for lab, s, _ in PATCH_BLOCKS if lab == label]
    cuts = set()
    if sec:
        for p in sections()[sec[0]]:
            for k in range(p["offset"] + 1, p["offset"] + p["size"]):
                cuts.add(k)  # positions inside a parameter: no chunk may start there
    out, off = [], 0
    while off < length:
        end = min(length, off + limit)
        while end < length and end in cuts and end > off + 1:
            end -= 1
        out.append((off, end - off))
        off = end
    return out


class WriteGateError(RuntimeError):
    pass


def find_param(block: str, name: str, fx_type: str | None = None) -> tuple[str, int, dict]:
    """(section, block third byte, param) for a block label (Common, OSC1, FX2, ...) and a parameter name; FX names
    may omit the type prefix when fx_type (the block's FX TYPE) is given."""
    for label, sec, third in PATCH_BLOCKS:
        if label.upper() != block.upper():
            continue
        ps = sections()[sec]
        cands = [name]
        if label.startswith("FX") and fx_type:
            types = [p for p in ps if p["name"] == "FX TYPE"][0]["display"].split(", ")
            if fx_type in types:
                cands.append(FX_PREFIXES[types.index(fx_type)] + " " + name)
        for c in cands:
            for p in ps:
                if p["name"].upper() == c.upper() and p["name"] != "Reserved":
                    return sec, third, p
        raise WriteGateError(f"no parameter {name!r} in {label}")
    raise WriteGateError(f"no block {block!r}")


def encode(p: dict, value) -> int:
    """The raw number for a displayed value (or a raw int inside the map's range)."""
    want = str(value).strip().upper()
    span = p["max"] - p["min"]
    if span <= 4096 and not p.get("value_offset"):
        for raw in range(p["min"], p["max"] + 1):
            if str(display(p, raw)).upper() == want:
                return raw
    try:
        v = int(value) + p.get("value_offset", 0)
    except (TypeError, ValueError):
        raise WriteGateError(f"{p['name']}: {value!r} is not one of its values ({p['display'][:80]})") from None
    if not p["min"] <= v <= p["max"]:
        raise WriteGateError(f"{p['name']}: {value} out of range {p['min']}..{p['max']}")
    return v


def to_bytes(p: dict, raw: int) -> bytes:
    if p["size"] == 1:
        return bytes([raw])
    return bytes((raw >> (4 * (p["size"] - 1 - i))) & 0x0F for i in range(p["size"]))


def set_param(dev, block: str, name: str, value) -> dict:
    fx_type = None
    if block.upper().startswith("FX"):
        sec, third, tp = find_param(block, "FX TYPE")
        a = add7(block_address(patch_base(0), third), tp["offset"])
        fx_type = display(tp, dev.read(a, 1)[0])
    sec, third, p = find_param(block, name, fx_type)
    raw = encode(p, value)
    data = to_bytes(p, raw)
    addr = add7(block_address(patch_base(0), third), p["offset"])
    before = dev.read(addr, p["size"])
    dev.t.write(build_dt1(MODEL_ID, to_bytes4(addr), data, DEVICE_ID))
    after = dev.read(addr, p["size"])
    if after != data:
        raise WriteGateError(f"read-back {after.hex(' ')} != written {data.hex(' ')} ({block} / {p['name']})")
    return {"block": block, "parameter": p["name"], "value": display(p, raw), "raw": raw,
            "before": before.hex(" "), "after": after.hex(" ")}


def scratch_patches() -> set[int]:
    from sy300_mcp.backup import data_dir
    f = data_dir() / "profile.json"
    return set(json.loads(f.read_text()).get("scratch_patches", [])) if f.exists() else set()


def store_patch(dev, patch: int, blocks: dict[str, bytes], confirm: str = "") -> dict:
    from sy300_mcp.backup import backup_patches, digest
    if not 1 <= patch <= 99:
        raise WriteGateError("patch 1-99")
    if patch not in scratch_patches():
        raise WriteGateError(f"U{patch:02d} is not a scratch patch: name scratch patches in "
                             "~/.local/share/sy300-mcp/profile.json {\"scratch_patches\": [..]} first")
    current = dev.patch_raw(patch)
    token = digest(current)[:12]
    if not confirm:
        out = backup_patches(dev, [patch])
        return {"patch": f"U{patch:02d}", "confirm_token": token, "backup": out.name,
                "blocks_to_write": [k for k, v in blocks.items() if current.get(k) != v]}
    if confirm != token:
        raise WriteGateError(f"U{patch:02d} changed since the token was issued (or wrong token); ask again")
    base = patch_base(patch)
    written = []
    for label, _, third in PATCH_BLOCKS:
        b = blocks.get(label)
        if b is None or current.get(label) == b:
            continue
        start = block_address(base, third)
        for off, n in chunks(label, len(b)):
            dev.t.write(build_dt1(MODEL_ID, to_bytes4(add7(start, off)), b[off:off + n], DEVICE_ID))
        if dev.read(start, len(b)) != b:
            raise WriteGateError(f"U{patch:02d} {label}: read-back differs after writing")
        written.append(label)
    return {"patch": f"U{patch:02d}", "written_blocks": written, "verified": True}


def edit_raw(raw: dict[str, bytes], changes: list[tuple[str, str, object]]) -> dict[str, bytes]:
    """Offline: a patch's raw blocks with [(block, parameter, displayed value), ...] applied (by the map, range-
    checked); "Patch Name" sets the 16 name bytes. Nothing is sent."""
    out = {k: bytearray(v) for k, v in raw.items()}
    for block, name, value in changes:
        if name == "Patch Name":
            out[block][0:16] = str(value)[:16].ljust(16).encode("ascii")
            continue
        fx_type = None
        if block.upper().startswith("FX"):
            _, _, tp = find_param(block, "FX TYPE")
            fx_type = display(tp, out[block][tp["offset"]])
        _, _, p = find_param(block, name, fx_type)
        out[block][p["offset"]:p["offset"] + p["size"]] = to_bytes(p, encode(p, value))
    return {k: bytes(v) for k, v in out.items()}


def empty_patch(template: dict[str, bytes]) -> dict[str, bytes]:
    """The free-slot patch "EMPTY": a clean pass-through: OSC1 INPUT
    with the filter bypassed and no LFO / sequencer, OSC2-3 off, FX1-4 off, every CTL / EXP / WAVE assign off."""
    from sy300_mcp.memory_map import sections
    ch: list[tuple[str, str, object]] = [("Common", "Patch Name", "EMPTY")]
    ch += [("Common", "Level", 100), ("Common", "Direct Level", 0),
           ("OSC1", "OSC SW", "ON"), ("OSC1", "Waveform", "INPUT"), ("OSC1", "Filter Type", "BYPASS"),
           ("OSC1", "Pitch", 0), ("OSC1", "Pitch Fine", 0), ("OSC1", "Detune", 0), ("OSC1", "AMP Level", 100),
           ("OSC1", "AMP Pan", "CENTER"),
           ("OSC1", "LFO Off/On 1", "OFF"), ("OSC1", "LFO Off/On 2", "OFF"), ("OSC1", "SEQ Sw", "OFF"),
           ("OSC2", "OSC SW", "OFF"), ("OSC3", "OSC SW", "OFF")]
    ch += [(f"FX{n}", "FX SW", "OFF") for n in (1, 2, 3, 4)]
    ch += [("CTL", p["name"], "OFF") for p in sections()["Patch CTL"] if "Assign Switch" in p["name"]]
    return edit_raw(template, ch)


def with_name(raw: dict[str, bytes], name: str) -> dict[str, bytes]:
    if any(not 32 <= ord(c) < 127 for c in name):
        raise WriteGateError("patch names are ASCII")
    return edit_raw(raw, [("Common", "Patch Name", name)])


def rename_temporary(dev, name: str) -> dict:
    """The temporary patch's name (16 ASCII bytes at Common 00 00), read back; kept only when stored."""
    data = with_name({"Common": bytes(51)}, name)["Common"][:16]
    addr = block_address(patch_base(0), 0x00)
    dev.t.write(build_dt1(MODEL_ID, to_bytes4(addr), data, DEVICE_ID))
    if dev.read(addr, 16) != data:
        raise WriteGateError("read-back of the name differs")
    return {"patch": "temporary", "name": name[:16]}


USB_ROUTINGS = ("STANDARD", "MIX", "RE-SYNTH", "DIRECT OFF")


def set_usb_routing(dev, routing: str) -> dict:
    """Set the SY-300's USB audio routing (SYSTEMP, not stored: STANDARD again at power-on) and read it back.
    RE-SYNTH sends USB audio from the computer into the synth / effect chain instead of the INPUT jack."""
    from sy300_mcp.transport import USB_ROUTING_ADDRESS
    r = routing.strip().upper()
    if r not in USB_ROUTINGS:
        raise WriteGateError(f"routing {routing!r}: one of {USB_ROUTINGS}")
    dev.t.write(build_dt1(MODEL_ID, USB_ROUTING_ADDRESS, bytes([USB_ROUTINGS.index(r)]), DEVICE_ID))
    got = dev.read((0x30 << 21) | 0x01, 1)[0]  # the same address, packed for device.read
    if got != USB_ROUTINGS.index(r):
        raise WriteGateError(f"Usb Audio Routing reads {got} after writing {r}")
    return {"usb_audio_routing": r, "verified": True}



SWITCH_ROLES = {"CTL2": ("PATCH DOWN", "CTL2"), "CTL3": ("PATCH UP", "CTL3")}


def set_switch_roles(dev, ctl2: str | None = None, ctl3: str | None = None) -> dict:
    """Set what the [DOWN/CTL2] and [UP/CTL3] footswitches do (System CTL, stored): "PATCH DOWN" / "CTL2" and
    "PATCH UP" / "CTL3" (Owner's Manual: MENU > CTL/EXP). As CTL2 / CTL3 they run each patch's CTL2 / CTL3 assigns;
    patches then change by Program Change or the SELECT knob, and the tuner opens from the PAGE button (pressing both
    switches no longer does). Each byte is read back."""
    from sy300_mcp.transport import SWITCH_ROLE_ADDRESSES
    out = {}
    for (sw, want), addr in zip((("CTL2", ctl2), ("CTL3", ctl3)), SWITCH_ROLE_ADDRESSES):
        if want is None:
            continue
        w = want.strip().upper()
        if w not in SWITCH_ROLES[sw]:
            raise WriteGateError(f"{sw}: one of {SWITCH_ROLES[sw]}")
        v = SWITCH_ROLES[sw].index(w)
        dev.t.write(build_dt1(MODEL_ID, addr, bytes([v]), DEVICE_ID))
        got = dev.read((addr[0] << 21) | (addr[1] << 14) | (addr[2] << 7) | addr[3], 1)[0]
        if got != v:
            raise WriteGateError(f"{sw} switch role reads {got} after writing {w}")
        out[sw] = w
    return {**out, "verified": True}


def set_midi_receive(dev, channel: int, omni: bool = False) -> dict:
    """Set the MIDI channel the unit obeys (System Common "MIDI Rx Channel", 1-16) and OMNI (on = every channel), and
    read both back. With OMNI off the unit ignores messages meant for other gear on the same cable."""
    from sy300_mcp.transport import MIDI_OMNI_ADDRESS, MIDI_RX_ADDRESS
    if not 1 <= int(channel) <= 16:
        raise WriteGateError("channel: 1-16")
    out = {}
    for addr, v, key in ((MIDI_RX_ADDRESS, int(channel) - 1, "rx_channel"), (MIDI_OMNI_ADDRESS, int(bool(omni)), "omni")):
        dev.t.write(build_dt1(MODEL_ID, addr, bytes([v]), DEVICE_ID))
        got = dev.read((addr[0] << 21) | (addr[1] << 14) | (addr[2] << 7) | addr[3], 1)[0]
        if got != v:
            raise WriteGateError(f"{key} reads {got} after writing {v}")
        out[key] = int(channel) if key == "rx_channel" else ("ON" if omni else "OFF")
    return {**out, "verified": True}
