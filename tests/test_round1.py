"""Round 1 tools offline: explain, compare / find, rig checks, PC plans, the write gate, set / store."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_map import raw  # noqa: E402

from sy300_mcp import memory_map as mm  # noqa: E402
from sy300_mcp.catalog import decode_raw, diff, features, matches  # noqa: E402
from sy300_mcp.roland import build_dt1  # noqa: E402
from sy300_mcp.transport import write_allowed  # noqa: E402

MODEL = bytes([0, 0, 0, 0x13])


def test_explain_flute_support():
    from sy300_mcp.explain import explain
    lines = explain(decode_raw(raw()))["summary"]
    text = "\n".join(lines)
    assert "OSC1: INPUT" in text and "A0..E6" in text and "FX2: COMP" in text and "HALL1" in text
    assert "signal flow: CH.A (OSC assigner A): FX2 -> FX1 -> FX3" in text and "after the output mixer (main): SUBOUT" in text


def test_compare_and_find():
    a = decode_raw(raw())
    r = raw()
    b_raw = dict(r)
    b = bytearray(r["Common"])
    b[0x10] = 50  # Level 190 -> 100
    b_raw["Common"] = bytes(b)
    d = diff(a, decode_raw(b_raw))
    assert d == [{"block": "Common", "parameter": "Level", "a": 190, "b": 100}]
    f = features(a)
    assert f["waveforms"] == ["INPUT"] and "COMP" in f["fx"] and matches(f, "input comp") and not matches(f, "seq")


def test_rig_checks():
    from sy300_mcp.rig import check, pc_plan
    sysc = {"Output Select": "AMP", "MIDI Rx Channel": "CH.1", "MIDI Omni Mode": "ON",
            "MIDI Program Change Output": "ON", "MIDI Sync Clock": "INTERNAL", "MIDI MAP Select": "FIX"}
    m = {c["item"]: c["status"] for c in check(dict(sysc, **{"MIDI Input Thru": "OFF", "MIDI Clock Out": "ON"}), "midi",
                                               rx_channel=1, chain_downstream=True)}
    assert m["MIDI Input Thru"] == "warn" and m["MIDI Clock Out"] == "warn"
    assert m["MIDI Rx Channel"] == "ok" and m["MIDI Omni Mode"] == "warn" and m["MIDI Program Change Output"] == "warn"
    assert m["MIDI Sync Clock"] == "warn"
    lp = {c["item"]: c for c in check(sysc, "loop", {"Direct Level": 0})}
    assert lp["Output Select"]["status"] == "warn" and lp["Patch Direct Level"]["status"] == "ok"
    assert pc_plan([{"song": "s", "sy300": "U05"}], rx_channel=3)[0]["bytes"] == "c2 04"
    with pytest.raises(ValueError):
        check(sysc, "bogus")


def test_write_gate():
    ok = lambda a: write_allowed(build_dt1(MODEL, bytes(a), b"\x00"))[0]  # noqa: E731
    assert ok([0x20, 0x00, 0x00, 0x10]) and ok([0x20, 0x04, 0x38, 0x00]) and ok([0x23, 0x0F, 0x50, 0x00])
    assert not ok([0x10, 0, 0, 0]) and not ok([0x00, 0, 0, 0]) and not ok([0x30, 0, 0, 0])
    assert not ok([0x23, 0x10, 0, 0]) and not ok([0x20, 0x00, 0x58, 0])
    assert not write_allowed(build_dt1(bytes([0, 0, 0, 0x55]), bytes([0x20, 0, 0, 0]), b"\x00"))[0]


def test_usb_routing_is_the_only_systemp_write():
    routing = bytes([0x30, 0x00, 0x00, 0x01])
    assert write_allowed(build_dt1(MODEL, routing, b"\x02"))[0]                       # RE-SYNTH
    assert not write_allowed(build_dt1(MODEL, routing, b"\x04"))[0]                   # out of range
    assert not write_allowed(build_dt1(MODEL, routing, b"\x02\x00"))[0]               # more than the one byte
    assert not write_allowed(build_dt1(MODEL, bytes([0x30, 0x00, 0x00, 0x00]), b"\x00"))[0]  # SY-300 OFF/ON
    for role in (bytes([0x10, 0x00, 0x08, 0x00]), bytes([0x10, 0x00, 0x08, 0x01])):   # footswitch roles
        assert write_allowed(build_dt1(MODEL, role, b"\x01"))[0]
        assert not write_allowed(build_dt1(MODEL, role, b"\x02"))[0]
        assert not write_allowed(build_dt1(MODEL, role, b"\x01\x00"))[0]
    assert not write_allowed(build_dt1(MODEL, bytes([0x10, 0x00, 0x08, 0x02]), b"\x00"))[0]  # Assign Hold Switch
    rx, omni = bytes([0x10, 0x00, 0x00, 0x27]), bytes([0x10, 0x00, 0x00, 0x28])          # MIDI receive
    assert write_allowed(build_dt1(MODEL, rx, b"\x0f"))[0] and not write_allowed(build_dt1(MODEL, rx, b"\x10"))[0]
    assert write_allowed(build_dt1(MODEL, omni, b"\x00"))[0] and not write_allowed(build_dt1(MODEL, omni, b"\x02"))[0]
    assert not write_allowed(build_dt1(MODEL, bytes([0x10, 0x00, 0x00, 0x29]), b"\x00"))[0]  # Tx channel: not allowed


class FakeUnit:
    def __init__(self, patches):
        self.mem = {}
        for n, blocks in patches.items():
            base = mm.patch_base(n)
            for label, _, third in mm.PATCH_BLOCKS:
                a = mm.block_address(base, third)
                for i, x in enumerate(blocks[label]):
                    self.mem[mm.add7(a, i)] = x
        self.t = self

    def write(self, msg):
        ok, why = write_allowed(msg)
        assert ok, why
        a = (msg[8] << 21) | (msg[9] << 14) | (msg[10] << 7) | msg[11]
        for i, x in enumerate(msg[12:-2]):
            self.mem[mm.add7(a, i)] = x

    def read(self, a, n):
        return bytes(self.mem[mm.add7(a, i)] for i in range(n))

    def patch_raw(self, n):
        base = mm.patch_base(n)
        return {label: self.read(mm.block_address(base, third), mm.block_size(sec))
                for label, sec, third in mm.PATCH_BLOCKS}


def test_set_param_by_displayed_value():
    from sy300_mcp.writes import WriteGateError, set_param
    u = FakeUnit({0: raw()})
    r = set_param(u, "FX4", "Time", "3.0s")  # FX4 is REVERB: "Reverb Time"
    assert r["parameter"] == "Reverb Time" and r["value"] == "3.0s"
    assert decode_raw(u.patch_raw(0))["FX4"]["Time"] == "3.0s"
    set_param(u, "Common", "Tempo", 96)  # 2-byte nibbled
    assert decode_raw(u.patch_raw(0))["Common"]["Tempo"] == 96
    with pytest.raises(WriteGateError):
        set_param(u, "Common", "Tempo", 999)
    with pytest.raises(WriteGateError):
        set_param(u, "FX4", "Nope", 1)


def test_store_needs_scratch_and_token(tmp_path, monkeypatch):
    from sy300_mcp.writes import WriteGateError, store_patch
    monkeypatch.setenv("SY300_MCP_DATA", str(tmp_path))
    blank = {k: bytes(len(v)) for k, v in raw().items()}
    u = FakeUnit({0: raw(), 50: blank})
    with pytest.raises(WriteGateError):
        store_patch(u, 50, raw())  # no scratch named
    (tmp_path / "profile.json").write_text(json.dumps({"scratch_patches": [50]}))
    first = store_patch(u, 50, raw())
    assert first["confirm_token"] and "Common" in first["blocks_to_write"]
    with pytest.raises(WriteGateError):
        store_patch(u, 50, raw(), confirm="nope")
    done = store_patch(u, 50, raw(), confirm=first["confirm_token"])
    assert done["verified"] and u.patch_raw(50) == raw()


def test_assign_targets_inferred_from_the_backup():
    from sy300_mcp.memory_map import assign_target, assign_targets
    t = assign_targets()
    assert t[0][0] == "OSC1 OSC SW" and t[7][0] == "OSC1 Pitch" and t[64][0] == "OSC2 OSC SW"
    assert t[71][0] == "OSC2 Sync" and t[73][0] == "OSC2 Pitch" and t[131][0] == "OSC3 OSC SW"
    assert [t[i][0] for i in (198, 392, 586, 780)] == ["FX1 FX SW", "FX2 FX SW", "FX3 FX SW", "FX4 FX SW"]
    assert t[977][0] == "Common Direct Level" and t[991][0] == "OSC1 HOLD"
    assert assign_target(5000)[0] == "target #5000"


def test_explain_names_assign_targets():
    from sy300_mcp.explain import explain
    text = "\n".join(explain(decode_raw(raw()))["summary"])
    assert "EXP assign 1 (patch): Common Direct Level 0 -> 200" in text


def test_dt1_chunks_never_split_a_parameter():
    from sy300_mcp.memory_map import PATCH_BLOCKS, block_size, sections
    from sy300_mcp.writes import chunks
    for label, sec, _ in PATCH_BLOCKS:
        size = block_size(sec)
        pieces = chunks(label, size)
        assert sum(n for _, n in pieces) == size and all(n <= 64 for _, n in pieces)
        starts = {o for o, _ in pieces}
        for p in sections()[sec]:
            assert not any(p["offset"] < o < p["offset"] + p["size"] for o in starts), (label, p["name"])
    assert 64 not in {o for o, _ in chunks("CTL", 960)}  # 62-65 = CTL1 Assign Target Max 3 stays whole
