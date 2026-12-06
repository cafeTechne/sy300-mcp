# SY-300 MCP recipes

Every function of the SY-300 (Owner's Manual e02, Parameter Guide e02, MIDI Implementation 1.00), with the tool that
reads / changes it, or the unit's steps where the server only reads (SYSTEM settings). The SysEx map is published, so
every patch and SYSTEM parameter is decoded; values are given as the unit displays them.

Writes: the TEMPORARY patch (what plays) is changed by `sy300_set` / `sy300_build` / `sy300_loop_setup` and discarded by
a patch change; User patches are written only through the store gates (`sy300_store`, `sy300_copy`, `sy300_rename`,
`sy300_init`: scratch patches only, a fresh backup, a confirm token, read-back). Scratch patches are the User numbers
listed in ~/.local/share/sy300-mcp/profile.json `{"scratch_patches": [..]}` (none by default; see the README).

Unit controls: [SELECT] knob, parameter knobs [1]-[4], PAGE buttons, [SYNTH/FX], [BLENDER], [WRITE], [MENU], [EXIT],
footswitches CTL1 / [I/CTL2] / [H/CTL3] (+ CTL4 / 5 and EXP on the rear jacks).

## A. Playing

### A1. What is playing
`sy300_current_patch` (number 1-169, name) -> `sy300_explain(0)`: oscillators (waveform, pitch, filter, envelopes,
LFOs, sequencer, note range), mixers, the signal flow by chain segment, FX1-4 with their type's settings, and the
controllers as they act (patch or system assign, PRESET functions, CTL2 / CTL3 as patch down / up).

### A2. Select a patch
Unit: [I/CTL2] / [H/CTL3] or [SELECT] (press + turn = steps of ten). U01-U99 user, P01-P70 presets
(`data/presets.json`: names and descriptions, e.g. P08 GR LEAD:CTL1=Oct, P26 OCEAN BLUE). From a MIDI controller:
program change on the SY-300's RX channel (section F).

### A3. Find a patch for a job
`sy300_find("input")` (guitar-shaped patches), `sy300_find("seq")`, `sy300_find("saw delay")` over the newest full
backup; `sy300_compare(a, b)` for the differences between two.

### A4. Hold the synth sound
A controller with PRESET function OSC1 / 2 / 3 / ALL HOLD (Parameter Guide "Holding OSC1-3"): `sy300_controls(0)` shows
which switch holds what; build one with `sy300_build({"base": "temporary", "assigns": [{"source": "CTL1", "slot": 1,
"target": "OSC ALL HOLD", "min": 0, "max": 1, "mode": "TOGGLE"}]}, write=True)`.

## B. Editing patches

### B1. Change one parameter of what plays
`sy300_set(block, parameter, value)`: block Common, CTL, Synth/Fx Chain, OSC Common, OSC1-3, FX1-4; FX parameters
without their type prefix (`sy300_set("FX4", "Time", "3.0s")`); values as displayed ("SAW", "-12dB", "L20", "CC#20").

### B2. Oscillators (OSC1-3)
WAVE / PITCH (OSC SW, Waveform incl. INPUT = the guitar itself, Pulse Width + PWM envelope, Detune, Sharpness, Pitch,
Pitch Fine, Pitch envelope, Pitch Bend depth / control), FILTER / AMP (Filter Type incl. BYPASS, Slope, Cutoff,
Resonance, filter envelope, AMP attack, Level, Pan), LFO1 / 2 (waveform, rate incl. note values, pitch / filter / amp /
PWM depth, dynamic depth, fade), SEQUENCER (SW, rate, depth, loop length, steps 1-16; OSC2 / 3 can link to OSC1's), LAYER
(Input Range Lower / Upper + fades: which notes an OSC plays, e.g. bass below and flute above). OSC Common: SYNC 2 / 3,
RING 2 / 3, SEQ link.

### B3. A patch from a description
`sy300_build(spec)` (preview in words) then `sy300_build(spec, write=True)` (into the temporary patch) and keep it with
`sy300_store`. Spec: name, Common (Tempo, Level, OSC Assign, mixers, Direct Level), OSC1-3 (map names; started from a
neutral oscillator), FX1-4 ("FX TYPE" + that type's parameters), Synth/Fx Chain, assigns by target name. Example:
`{"name": "BIG SAW", "OSC1": {"Waveform": "SAW", "Filter Type": "LPF", "Filter Cutoff": 55, "Detune": 8},
"OSC2": {"Waveform": "SAW", "Pitch": -12}, "FX1": {"FX TYPE": "CHORUS", "FX SW": "ON", "Rate": 30},
"assigns": [{"source": "EXP", "slot": 1, "target": "OSC1 Filter Cutoff", "min": 20, "max": 90}]}`.

### B4. Sound-design starting points (spec sketches)
- Pad: OSC1 SAW + OSC2 SAW detuned, LPF cutoff ~50, AMP attack 40-60, FX CHO+REV.
- Bass: OSC1 SQR or SAW Pitch -12, LPF cutoff 30-45 res 20, Input Range Upper ~C3 (low strings only).
- Lead: OSC1 SAW, OSC2 SQR Pitch +12 (or +7), LPF 70, FX DELAY.
- Organ: OSC1-3 SIN at 0 / +12 / +19, AMP attack 0, FX ROTARY.
- Guitar-shaped: OSC1 INPUT with LPF + LFO filter depth (P26 OCEAN BLUE style), Direct Level up for clean blend.
- Sequenced: SEQ Sw ON on OSC1 (filter or pitch steps), Rate a note value synced to the tempo or an external MIDI clock.

### B5. Effects
FX1-4: CHORUS, CHO+DLY, CHO+REV, COMP, DELAY, DLY+REV, EQ, FLANGER, ISOLATOR, LIMITER, LO-FI, OD/DS, PAN, PHASER, REVERB,
ROTARY, SLICER, SLOW GEAR, TOUCH WAH, TREMOLO, UNI-V. Each FX keeps every type's settings (`sy300_patch(.., all_fx_types=True)`).
Order: Synth/Fx Chain (12 slots: FX1-4, SUBOUT and 7 SPLIT markers cutting the flow into OSC1 / OSC2 / OSC3 / CH.A /
CH.B / after the OSC mixer / THRU-RETURN / after the output mixer; segment names fitted, confirm on the chain screen).

### B6. Mixers, THRU / RETURN, SUB OUT, input
Common: OSC Assign (which OSCs feed CH.A / CH.B), OSC MIXER balance / levels / pans, OUTPUT MIXER (synth vs return),
DIRECT LEVEL (the dry guitar), Return Level / Phase, Sub Output Level, INPUT SENS PATCH or SYSTEM + patch input sens /
balances / bass mode / input comp.

### B7. Blender (new sounds by accident)
Unit: [BLENDER], knobs [1]-[4] pick the patch for OSC1 / OSC2 / OSC3 / CHAIN, AUTO shuffles (speed SLOW / MID / FAST),
history CUR, -1 .. -99. Read the current blend: `sy300_system("BLENDER")` -> "blender" (e.g. P24 OSC1-3 + chain). Keep a
result with [WRITE] (or `sy300_store` from the temporary patch).

### B8. Save, copy, rename, reset
`sy300_store(n, "temporary")`, `sy300_copy(source, n)`, `sy300_rename(n, "NAME")` (n = 0: the temporary patch, no gate),
`sy300_init(n)` (EMPTY); each with + confirm. Unit: [WRITE] > select U01-U99 > name > [WRITE] (presets cannot be
overwritten). Backups: `sy300_backup`, `sy300_backups`; restore with `sy300_copy(n, n, backup="<time>")`.

## C. Controllers

### C1. CTL1-5, EXP, MIDI CC assigns
Per controller six assign slots (target, min / max, MOMENT / TOGGLE, source range, legato, patch select). Each slot is
either the patch's or the system's (System CTL "SYSTEM PATCH"); MANUAL assigns change a target, PRESET assigns run a
function (OSC1-3 SW, FX1-4 SW, OSC1-3 / ALL HOLD, BPM TAP). See them: `sy300_controls(n)`. Build them:
`sy300_build({"base": "temporary", "assigns": [...]}, write=True)`. CTL2 / CTL3 = PATCH DOWN / UP or controllers
(System CTL). Unit: [MENU] > CTL/EXP (CTL MODE PATCH / SYSTEM, ASSIGN MODE PRESET / MANUAL).

### C2. Quick knobs
SYSTEM Knob Setting 1-8 (`sy300_system()["quick_knobs"]`): e.g. LEVEL, TEMPO, SYNTH LEVEL, OUTPUT BALANCE, OSC1-3 LEVEL,
OSC MIX BALANCE. Change on the unit (MENU > SYSTEM > KNOB).

## D. SYSTEM (read here, change on the unit)

`sy300_system("Common,CTL,PCMAP,SYSTEMP")`: noise filter, input settings 1-3 (sens, balance, bass mode, input comp),
OUTPUT SELECT LINE / AMP, main / sub output modes and levels, global EQs, MIDI, USB audio levels, patch extent, tuner
pitch / sound, top page display; SYSTEMP: SY-300 on / off, USB AUDIO ROUTING (STANDARD / MIX / RE-SYNTH / DIRECT OFF).
- Output for the device connected (Owner's Manual): MENU > SYSTEM > OUTPUT: OUTPUT SELECT LINE (mixer, monitors,
  headphones, an effects-loop RETURN) or AMP (a guitar amp).
- Bass: MENU > SYSTEM > INPUT: an INPUT SETTING with BASS MODE ON; a patch can use the system's or its own (INPUT SENS
  PATCH / SYSTEM).
- Re-amping over USB: SYSTEMP USB AUDIO ROUTING RE-SYNTH (the SY-300 processes audio from the computer).

## E. MIDI and CCs
- Every message: `sy300_midi_implementation()`: CC#0 / #32 bank (0 = U01-U99, 1 = P01-P70), CC#1-31 / 64-95 in (MIDI CC
  assigns) and out (CTL1-5 / EXP OUT), program change, clock out always, clock in with start / stop (SYNC CLOCK AUTO /
  MIDI), active sensing.
- Settings: `sy300_midi()`; per patch: `sy300_midi_map(n)`; over all patches: `sy300_midi_map(all_patches=True)`.
- Drive an SY-300 parameter from a MIDI controller: a MIDI CC assign (`sy300_build` with `{"source": "MIDI CC",
  "slot": 1, "cc": "CC#20", "target": "...", "min": .., "max": ..}`), then `sy300_cc_plan(20, [0.0, 1.0], channel=1)`
  for the messages the controller must send.

## F. In a larger rig
- MIDI: a controller (MIDI foot controller, another processor's patch MIDI, a DAW) -> optionally a MIDI thru box ->
  the SY-300 on its own channel; `sy300_rig_check("midi", rx_channel=n)` (RX channel, OMNI OFF, PC OUT OFF, SYNC CLOCK
  AUTO / MIDI; `chain_downstream=True` when another unit hangs off the SY-300's MIDI OUT). Program changes per song:
  `sy300_pc_plan`.
- Audio in a host processor's effects loop (host SEND -> SY-300 INPUT, MAIN OUT R (MONO) -> host RETURN):
  `sy300_loop_setup("A" | "B" | "C" | "D")` (the patch side: DIRECT LEVEL 0, synth only for A / B) and
  `sy300_rig_check("loop", patch)` (OUTPUT SELECT LINE, mono MAIN R). A: the host sends only the treble strings; B: only
  the bass strings; C: parallel colour (the host mixes dry + return); D: split rig, the SY-300 into its own amp.

## G. Developers
`tools/extract_map.py` (the MIDI Implementation -> data/memory_map.json, truncated lists completed), `sy300_read`
(raw RQ1), the inferred assign target table (`memory_map.assign_targets`, checked by 159 user assigns and the quick
knobs).
