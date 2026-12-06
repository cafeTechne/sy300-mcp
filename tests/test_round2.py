"""SY-300 round 2: complete value lists, effective controls, blender, quick knobs."""
import json
from pathlib import Path

from sy300_mcp import memory_map as mm
from sy300_mcp.controls import blender, control_lines, effective_controls, quick_knobs

FIX = Path(__file__).parent / "fixtures" / "flute_support.json"


def test_every_value_list_is_complete():
    short = []
    for sec, ps in mm.sections().items():
        for p in ps:
            toks = [t.strip() for t in p["display"].split(",") if t.strip()]
            if len(toks) > 1 and len(mm.expand(toks)) < p["max"] - p["min"] + 1:
                short.append(p["name"])
    assert short == []
    rate = [p for p in mm.sections()["Patch FX"] if p["name"] == "Chorus Rate"][0]
    assert mm.display(rate, 116) == "32TH" and mm.display(rate, 101) == "WHL"
    dual = [p for p in mm.sections()["Patch FX"] if p["name"] == "Delay Dual Time 1"][0]
    assert mm.display(dual, 1013) == "WHL"


def test_effective_controls_patch_vs_system_and_presets():
    r = {k: bytes.fromhex(v) for k, v in json.loads(FIX.read_text()).items()}
    pctl = mm.decode_block("Patch CTL", r["CTL"])
    sysc = {"CTL1 SYSTEM PATCH 1": "SYSTEM", "CTL1 Assign Switch 1": "ON", "CTL1 Assign Target 1": 198,
            "CTL1 Assign Target Min 1": 0, "CTL1 Assign Target Max 1": 1, "CTL1 Source Mode 1": "TOGGLE",
            "CTL1 Assign Preset/Manual 1": "PRESET", "CTL2 Down Or CTL": "PATCH DOWN", "CTL3 Up Or CTL": "CTL3",
            "Assign Hold Switch": "ON"}
    eff = effective_controls(pctl, sysc, {"System CTL1 Assign Preset Number 1": "FX1 SW"})
    assert eff["CTL1"][0]["scope"] == "SYSTEM" and eff["CTL1"][0]["target"] == "preset function FX1 SW"
    assert eff["EXP"][0]["target"] == "Common Direct Level"  # the patch's own (no SYSTEM switch)
    assert "CTL2 = PATCH DOWN, CTL3 = CTL3" in control_lines(eff)


def test_blender_and_quick_knobs():
    b = blender({"Blender OSC 1": 366, "Blender OSC 2": 367, "Blender OSC 3": 3, "Blender Chain": 122})
    assert b["OSC1"] == "P24 OSC1" and b["OSC3"] == "U02 OSC1" and b["chain"] == "P24"
    k = quick_knobs({"Knob Setting1": 974, "Knob Setting5": 20})
    assert k["KNOB1"] == "Common Level" and k["KNOB5"] == "OSC1 AMP Level"


def test_rename_copy_init_through_the_gates(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from test_round1 import FakeUnit, raw
    from sy300_mcp.writes import empty_patch, rename_temporary, store_patch, with_name
    monkeypatch.setenv("SY300_MCP_DATA", str(tmp_path))
    (tmp_path / "profile.json").write_text(json.dumps({"scratch_patches": [50]}))
    u = FakeUnit({0: raw(), 50: empty_patch(raw())})
    assert rename_temporary(u, "NEW LEAD")["name"] == "NEW LEAD"
    assert u.patch_raw(0)["Common"][:16] == b"NEW LEAD        "
    t = store_patch(u, 50, with_name(u.patch_raw(0), "COPY"))
    store_patch(u, 50, with_name(u.patch_raw(0), "COPY"), confirm=t["confirm_token"])
    assert u.patch_raw(50)["Common"][:4] == b"COPY"
    t = store_patch(u, 50, empty_patch(u.patch_raw(50)))
    store_patch(u, 50, empty_patch(u.patch_raw(50)), confirm=t["confirm_token"])
    assert u.patch_raw(50)["Common"][:5] == b"EMPTY"


def test_build_from_description():
    from sy300_mcp import memory_map as mm2
    from sy300_mcp.build import build_raw
    from sy300_mcp.catalog import decode_raw
    r = {k: bytes.fromhex(v) for k, v in json.loads(FIX.read_text()).items()}
    spec = {"name": "BIG SAW", "Common": {"Tempo": 100},
            "OSC1": {"Waveform": "SAW", "Filter Type": "LPF", "Filter Cutoff": 55},
            "OSC2": {"Waveform": "SAW", "Pitch": -12},
            "FX1": {"FX TYPE": "CHORUS", "FX SW": "ON", "Rate": 30},
            "assigns": [{"source": "CTL1", "slot": 1, "target": "OSC2 OSC SW", "min": "OFF", "max": "ON",
                         "mode": "TOGGLE"},
                        {"source": "MIDI CC", "slot": 2, "cc": "CC#20", "target": "Common Direct Level", "min": 0,
                         "max": 200}]}
    p = decode_raw(build_raw(spec, r))
    assert p["Common"]["Patch Name"] == "BIG SAW" and p["Common"]["Tempo"] == 100
    assert p["OSC2"]["Pitch"] == -12 and p["OSC2"]["LFO Off/On 1"] == "OFF" and p["OSC2"]["AMP Pan"] == "CENTER"
    assert p["OSC3"]["OSC SW"] == "OFF" and p["FX1"]["FX TYPE"] == "CHORUS" and p["FX1"]["Rate"] == 30
    assert p["CTL"]["CTL1 Assign Target 1"] == mm2.target_number("OSC2 OSC SW")
    assert p["CTL"]["MIDI CC Source Number 2"] == "CC#20"


def test_loop_layout_specs():
    import pytest
    from sy300_mcp.build import build_raw
    from sy300_mcp.catalog import decode_raw
    from sy300_mcp.rig import loop_spec
    r = {k: bytes.fromhex(v) for k, v in json.loads(FIX.read_text()).items()}
    spec = loop_spec("a")
    spec.pop("_what")
    p = decode_raw(build_raw(spec, r))
    assert p["Common"]["Direct Level"] == 0 and p["Common"]["OUTPUT Mixer Balance"] == "S100:0R"
    assert p["OSC1"]["Waveform"] == "INPUT"  # base "temporary": the patch itself is kept
    with pytest.raises(ValueError):
        loop_spec("E")
