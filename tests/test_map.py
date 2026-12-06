"""The SY-300 map and decoder, offline, against patch 1 "Flute Support" read from the unit (2026-12-01)."""
import json
from pathlib import Path

import pytest

from sy300_mcp import memory_map as mm
from sy300_mcp.roland import to_bytes4

FIX = Path(__file__).parent / "fixtures" / "flute_support.json"


def raw():
    return {k: bytes.fromhex(v) for k, v in json.loads(FIX.read_text()).items()}


def test_every_section_tiles_without_gaps():
    for name, ps in mm.sections().items():
        pos = 0
        for p in sorted(ps, key=lambda p: p["offset"]):
            assert p["offset"] == pos, (name, p["name"])
            pos += p["size"]


def test_patch_addresses_match_the_document():
    assert to_bytes4(mm.patch_base(0)) == bytes([0x20, 0, 0, 0])
    assert to_bytes4(mm.patch_base(1)) == bytes([0x20, 0x04, 0, 0])
    assert to_bytes4(mm.patch_base(99)) == bytes([0x23, 0x0C, 0, 0])
    assert to_bytes4(mm.block_address(mm.patch_base(1), 0x38)) == bytes([0x20, 0x04, 0x38, 0x00])
    assert to_bytes4(mm.add7(0x20 << 21, 130)) == bytes([0x20, 0x00, 0x01, 0x02])
    with pytest.raises(ValueError):
        mm.patch_base(100)


def test_decode_flute_support():
    r = raw()
    assert len(r["CTL"]) == mm.block_size("Patch CTL") == 960
    c = mm.decode_block("Patch Common", r["Common"])
    assert c["Patch Name"] == "Flute Support" and c["Tempo"] == 120 and c["Level"] == 190
    fx = {f: mm.active_fx(mm.decode_block("Patch FX", r[f])) for f in ("FX1", "FX2", "FX3", "FX4")}
    assert fx["FX2"]["FX TYPE"] == "COMP" and fx["FX2"]["Type"] == "BOSS COMP"
    assert fx["FX4"]["FX TYPE"] == "REVERB" and fx["FX4"]["Time"] == "2.5s"
    assert mm.decode_block("Patch Oscillator", r["OSC1"])["Waveform"] == "INPUT"


def test_display_lists_and_ranges():
    p = {"name": "x", "min": 0, "max": 168, "display": "U01 - U99, P01 - P70"}
    assert mm.display(p, 0) == "U01" and mm.display(p, 99) == "P01" and mm.display(p, 168) == "P70"
    q = [p for p in mm.sections()["Patch FX"] if p["name"] == "Chorus+Delay Chorus High Cut"][0]
    assert mm.display(q, 14) == "FLAT"  # the document cuts this list short; filled from a complete one


def test_query_never_sends_a_write():
    from sy300_mcp.transport import WriteRefusedError
    from sy300_mcp.roland import build_dt1
    from sy300_mcp.transport import RawMidiTransport
    t = RawMidiTransport.__new__(RawMidiTransport)
    with pytest.raises(WriteRefusedError):
        t.query(build_dt1(bytes([0, 0, 0, 0x13]), bytes([0x20, 0, 0, 0]), b"\x00"))
