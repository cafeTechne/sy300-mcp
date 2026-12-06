"""CC audit (2026-12-02): MIDI implementation, MIDI CC assigns, CC outs, CC plans."""
import pytest

from sy300_mcp import memory_map as mm
from sy300_mcp.midi import IMPLEMENTATION, cc_plan, patch_midi_map, source_cc


def test_implementation_lists_every_cc():
    assert set(IMPLEMENTATION["cc"]) == {"0", "32", "1-31", "64-95"}


def test_source_number_is_1_to_63():
    assert source_cc(1) == "CC#1" and source_cc(31) == "CC#31" and source_cc(32) == "CC#64" and source_cc(63) == "CC#95"
    p = [x for x in mm.sections()["Patch CTL"] if x["name"] == "MIDI CC Source Number 1"][0]
    assert mm.display(p, 32) == "CC#64"


def test_midi_map_listens_and_sends():
    ctl = {"MIDI CC Assign Switch 1": "ON", "MIDI CC Source Number 1": 20, "MIDI CC Assign Target 1": 977,
           "MIDI CC Assign Target Min 1": 0, "MIDI CC Assign Target Max 1": 100, "MIDI CC Source Mode 1": "MOMENT"}
    m = patch_midi_map(ctl, {"MIDI CTL1 Out": "CC#81", "MIDI CTL2 Out": "OFF"})
    assert m["listens"][0]["cc"] == "CC#20" and m["listens"][0]["target"] == "Common Direct Level"
    assert m["sends"] == [{"controller": "CTL1", "cc": "CC#81"}]
    assert cc_plan(20, [1.0], channel=2)[0]["bytes"] == "b1 14 7f"
    with pytest.raises(ValueError):
        cc_plan(50, [0.5])
