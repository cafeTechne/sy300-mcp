# SY-300: how the SysEx was mapped and checked

A log of what was tested on a real SY-300 (Linux, USB) and how. The decoded map is in
`src/sy300_mcp/data/memory_map.json`. BOSS's manuals (Owner's Manual, Parameter Guide, MIDI Implementation) are free
downloads from boss.info / roland.com; `tools/manual_text.py` turns them into column-ordered text for an LLM.

## SysEx (published in the SY-300 MIDI Implementation; verified on the unit)

- Identity reply `F0 7E 10 06 02 41 13 03 00 00 ...`: device ID 10h, family 0313h; model ID **00 00 00 13**.
- Map: Setup 00 00 00 00, System 10 00 00 00, Patch (Temporary) 20 00 00 00, User n at 20 04 00 00 + (n-1) x 4 in
  the second byte (User 99 = 23 0C), SYSTEMP 30. Patch blocks: Common, CTL (960 bytes), Synth/Fx Chain, OSC Common,
  OSC1-3, FX1-4 (226 bytes; every FX type's settings are stored at once). Extracted by `tools/extract_map.py` (about
  1,800 parameters; every section tiles without gaps). The document cuts about 100 long value lists short; they are
  filled from complete lists of the same parameter kind (6 tempo-synced RATE lists stay incomplete).
- The unit answers a long RQ1 in pieces ending at internal boundaries (CTL: 62 bytes): `device.read` continues from
  where an answer ended.
- The SY-300 streams MIDI clock (F8) while a tempo-based patch is loaded, even in the middle of a SysEx reply: the
  transport strips realtime bytes.

## Assign TARGET numbers

Not in the documents. Inferred from 159 assigns in a 99-patch backup (every stored min / max falls inside its
parameter's range): a running index over the patch's parameters in map order, reserved bytes skipped: OSC1 0-63, OSC2
64-130 / OSC3 131-197 (SYNC, RING after SHARPNESS; SEQ LINK SW after STEP16), FX1-4 from 198 in steps of 194, Patch
Common LEVEL .. OUTPUT MIXER RETURN PAN 974-990, then CONTROL (991 OSC1 HOLD ..). `memory_map.assign_targets()`; e.g.
EXP -> 977 DIRECT LEVEL 0 -> 200 (dry guitar blend). Also checked against the system quick-knob settings.

## Writes

- DT1 into the temporary patch is heard at once and read back exactly; it is lost on a patch change.
- Whole patches stored into User n (block by block, each block read back) persist through a power cycle.
- The transport refuses any DT1 outside the temporary patch and User 1-99 (no Setup or System writes; of SYSTEMP only
  the one byte Usb Audio Routing, 30 00 00 01, which the unit resets to STANDARD at power-on: `writes.set_usb_routing`
  sets RE-SYNTH so a computer can re-amp a dry take through a patch).

## Unit session: signal flow and write tools

- Signal flow confirmed on the SYNTH/FX screen: the 12 chain slots hold FX1-4, SUBOUT and 7 SPLIT markers; the 8
  segments are OSC1, OSC2, OSC3, CH.A (top path after the OSC assigner), CH.B (dotted bottom path), after the OSC MIXER,
  THRU/RETURN (into the OUTPUT MIXER), after the OUTPUT MIXER (SUB, then MAIN).
- Write tools seen working on the display: `sy300_build` (the name), `sy300_set` (OSC1 CUTOFF 80), `sy300_store` (a
  built saw patch with its cutoff kept), `sy300_copy` + `sy300_rename`, `sy300_init` (back to EMPTY).

## Not covered

- SYSTEM settings are read and decoded but never written (change them on the unit; `sy300_rig_check` names the menu).
- USB audio is not used by the server (MIDI only).
