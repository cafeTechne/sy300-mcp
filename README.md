# sy300-mcp: an MCP server for the BOSS SY-300 Guitar Synthesizer

A **Model Context Protocol** server that lets an AI assistant (any MCP client) read, explain and program a **BOSS
SY-300** guitar synthesizer over USB.

The SY-300's full parameter map is published in BOSS's MIDI Implementation, but it is a 1,800-row address table that
no one wants to read by hand. This project turns it into tools an assistant can use: every patch and SYSTEM parameter
decoded to the values the unit displays, patches described in words, patches built from a description, controllers
and MIDI explained, plus writes to the unit behind safety gates.

> Status: works on a real SY-300 on Linux (USB MIDI). Issues and pull requests are welcome, especially macOS /
> Windows transport support.

## What an assistant can do with it

- **Explain** any patch in words: the three oscillators (waveform, pitch, filter, envelopes, LFOs, step sequencer,
  note range), the mixers, the signal chain, FX1-4 with their settings, and what every controller does.
- **Find and compare** patches: search the 99 user patches by name, waveform, effect or "seq"; list the differences
  between two patches, or between a patch and its backup.
- **Edit what is playing:** change any parameter of the temporary patch by name and displayed value
  (`"Filter Cutoff": 60`, `"Waveform": "SAW"`, `"Time": "2.5s"`). Range-checked by the map and read back.
- **Build a patch from a description:** oscillators, FX types and their settings, the chain order, and CTL / EXP /
  MIDI CC assigns by target name. A preview in words comes first; then it is written to the temporary patch.
- **Save, copy, rename, reset** user patches, but only into patches you have marked as scratch, each after a fresh
  backup and a confirm token, verified block by block.
- **Back up** all 99 user patches and search the backups offline.
- **MIDI:** read the MIDI settings and the program change map, list which CCs each patch listens to, plan the CC and
  program change messages a controller must send, and check the setup for a rig: in a host processor's effects loop,
  or switched by a MIDI controller.

## Requirements

- **Linux** with ALSA (`amidi`, from `alsa-utils`). The SY-300 is USB-MIDI class compliant on Linux: `amidi -l`
  lists "SY-300". macOS / Windows aren't supported yet; the transport (`src/sy300_mcp/transport.py`) is the only
  part to port.
- **Python 3.10+**.
- Your user needs access to `/dev/snd/*` (the `audio` group on most distributions).
- Any MCP client: a desktop assistant app, an IDE assistant, a CLI agent, or your own client using an MCP SDK.

## Install

```bash
git clone https://github.com/cafeTechne/sy300-mcp.git
cd sy300-mcp
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
scripts/check.sh            # offline tests; never touches the hardware
```

Connect the SY-300 by USB and check that it is seen:

```bash
amidi -l                    # a line like "IO  hw:2,0,0  SY-300 ..."
```

## Connect an MCP client

It is a **stdio** MCP server. The command is `/path/to/sy300-mcp/.venv/bin/sy300-mcp`, with no arguments. In a client
that uses the common `mcpServers` JSON format:

```json
{
  "mcpServers": {
    "sy300": { "command": "/path/to/sy300-mcp/.venv/bin/sy300-mcp" }
  }
}
```

Optional environment variable: `SY300_MCP_DATA` moves the data folder (backups and the scratch-patch profile) from
the default `~/.local/share/sy300-mcp`.

Restart the client and ask it to call `sy300_get_identity`. It should answer with model ID `00 00 00 13`. Then try:

- *"What patch is the SY-300 playing, and how does it work?"*
- *"Back up all my SY-300 patches, then find every patch that uses the step sequencer."*
- *"Make the current patch darker and add a long hall reverb on FX4."*
- *"Build a pad: two detuned saws, slow attack, low-pass around 50, chorus and reverb. Show me first, then load it."*
- *"Make CTL1 toggle the oscillators an octave down, and let the expression pedal blend in the dry guitar."*
- *"Store what is playing into U05 as WARM PAD."* (U05 must be a scratch patch, see below.)

## Writes and safety

Read tools never change the unit. Writes have two levels:

1. **The temporary patch** (what is playing): `sy300_set`, `sy300_build(write=True)`, `sy300_loop_setup(write=True)`
   and `sy300_rename(0, ...)` change it directly. It is the SY-300's edit buffer: nothing is stored, and selecting
   another patch discards the changes. Keep a result with `sy300_store` or the unit's [WRITE].
2. **User patches U01-U99** (`sy300_store`, `sy300_copy`, `sy300_rename`, `sy300_init`) go through the **store
   gate**:
   - Only patches listed as scratch can be written. **None are listed by default.** Create
     `~/.local/share/sy300-mcp/profile.json`:

     ```json
     {"scratch_patches": [90, 91, 92, 93, 94, 95, 96, 97, 98, 99]}
     ```

     These are the User numbers the assistant may overwrite. Pick patches you don't mind losing.
   - The first call backs up the target patch and returns a `confirm_token`. Nothing is written yet.
   - The second call, with `confirm=<token>`, writes the patch. Each block is read back and compared. If the patch
     changed in between, the token no longer matches and the write is refused.

The transport refuses any write outside the temporary patch and User 1-99: the SYSTEM settings, Setup and the
presets P01-P70 are never written. SYSTEM settings are read and explained; change them on the unit
(`sy300_rig_check` names the menu). The one exception is the run-time **USB audio routing** (SYSTEMP, reset to
STANDARD at every power-on): `writes.set_usb_routing(dev, "RE-SYNTH")` lets a computer play a dry guitar take
through a patch and record the result (re-amping), and should be set back to STANDARD afterwards. The other is the
role of the two footswitches (System CTL, stored): `writes.set_switch_roles(dev, ctl2="CTL2", ctl3="CTL3")` turns
[DOWN/CTL2] [UP/CTL3] from patch down / up into CTL2 / CTL3, for a unit that changes patches by Program Change.
And the MIDI receive channel: `writes.set_midi_receive(dev, channel=2, omni=False)` (System, stored). One process owns the MIDI port at a time (an advisory lock in `/tmp`).

**Back up first:** `sy300_backup()` saves all 99 user patches as raw blocks to
`~/.local/share/sy300-mcp/backups/<time>/` (read-only on the unit). Restore one with
`sy300_copy(n, n, backup="<time>")` (n must be a scratch patch).

`tools/free_patches.py U90 U91 ...` marks patches as scratch and wipes them to EMPTY (a clean guitar pass-through),
each after its own backup. Use it only on patches you want gone.

## Tools

| Tool | What it does |
|---|---|
| `sy300_about` | What the server knows: SysEx facts and how they were mapped. Offline. |
| `sy300_get_identity` | The USB MIDI port and the identity reply (device ID, family, model ID). |
| `sy300_current_patch` | The patch playing now: number and name. |
| `sy300_list_patches` | The names of User 1-99 (about 25 s). |
| `sy300_patch(patch, blocks, all_fx_types)` | A patch decoded, with values as the unit displays them. 0 = temporary, 1-99 = User n. |
| `sy300_explain(patch)` | A patch in words: oscillators, mixers, chain, FX, controllers. |
| `sy300_compare(a, b, backup)` | The decoded differences between two patches, or a patch and its backup. |
| `sy300_find(query, backup)` | Offline search of a backup by name, waveform, FX type or "seq". |
| `sy300_controls(patch)` | CTL1-5 / EXP / MIDI CC assigns as they act (patch or system assign, PRESET functions). |
| `sy300_system(blocks)` | SYSTEM settings: Common, CTL, PCMAP, SYSTEMP, BLENDER, ASSIGNPRESET; the quick knobs. |
| `sy300_midi()` | MIDI settings and the program change map entries that differ from "PC n = patch n". |
| `sy300_midi_implementation()` | Every MIDI message the SY-300 sends and receives. Offline. |
| `sy300_midi_map(patch, backup, all_patches)` | The CCs a patch listens to and the CCs the unit sends; or a CC usage table over all patches. |
| `sy300_cc_plan(cc, steps, channel)` | The CC messages a controller must send to drive a MIDI CC assign. Plan only. |
| `sy300_pc_plan(songs, rx_channel, map_select)` | The program change per song for a set list. Plan only. |
| `sy300_rig_check(role, patch, rx_channel, loop_mode, chain_downstream)` | Readiness for an effects loop (`"loop"`) or MIDI control (`"midi"`): ok / warn / info and the menu to fix. |
| `sy300_set(block, parameter, value)` | Change one parameter of the temporary patch. |
| `sy300_build(spec, write)` | A patch from a description: preview, or written to the temporary patch. |
| `sy300_loop_setup(layout, write)` | Effects-loop layout A-D applied to the temporary patch. |
| `sy300_store(patch, source, source_patch, confirm)` | Store the temporary patch (or a backup's patch) into a scratch User patch. Gated. |
| `sy300_copy(source, destination, backup, confirm)` | Copy a patch into a scratch patch. Gated. |
| `sy300_rename(patch, name, confirm)` | Rename the temporary patch (no gate) or a scratch patch (gated). |
| `sy300_init(patch, confirm)` | Reset a scratch patch to EMPTY. Gated. |
| `sy300_backup(first, last)` / `sy300_backups()` | Back up User patches; list backups. |
| `sy300_read(address, size)` | A raw RQ1 read, for developers. |

### Building a patch

`sy300_build` takes a spec with values as the unit displays them. Each one is range-checked against the map:

```json
{
  "base": "empty",
  "name": "BIG SAW",
  "Common": {"Tempo": 120, "Direct Level": 0},
  "OSC1": {"Waveform": "SAW", "Filter Type": "LPF", "Filter Cutoff": 55, "Detune": 8},
  "OSC2": {"OSC SW": "ON", "Waveform": "SAW", "Pitch": -12},
  "FX1": {"FX TYPE": "CHORUS", "FX SW": "ON", "Rate": 30},
  "assigns": [
    {"source": "EXP", "slot": 1, "target": "OSC1 Filter Cutoff", "min": 20, "max": 90},
    {"source": "CTL1", "slot": 1, "target": "OSC ALL HOLD", "min": 0, "max": 1, "mode": "TOGGLE"}
  ]
}
```

- `base`: `"empty"` (a clean start), `"temporary"` (what is playing) or a User number.
- Blocks: `Common`, `OSC1`-`OSC3`, `OSC Common`, `FX1`-`FX4` and `Synth/Fx Chain`. Parameter names are as `sy300_patch`
  shows them; FX parameters go without their type prefix.
- Assign sources: `CTL1`-`CTL5`, `EXP`, `MIDI CC` (with `"cc": "CC#20"`), with 6 slots each.

The full format is in [`src/sy300_mcp/build.py`](src/sy300_mcp/build.py).

### In a larger rig

- **Effects loop:** host SEND -> SY-300 INPUT, SY-300 MAIN OUT R (MONO) -> host RETURN, SYSTEM OUTPUT SELECT = LINE.
  `sy300_loop_setup` sets the patch side of four layouts:
  - A: the host sends the treble strings and the SY-300 replaces them.
  - B: the host sends the bass strings and the SY-300 plays bass.
  - C: parallel colour; the host mixes the dry signal with the return.
  - D: split rig; the SY-300 feeds its own amp.

  Then `sy300_rig_check("loop", patch)` checks the SYSTEM side.
- **MIDI control:** `sy300_rig_check("midi", rx_channel=n)` checks the RX channel, OMNI, PC OUT, MAP SELECT and SYNC
  CLOCK for a controller on channel n. `sy300_pc_plan` lists the program change per song.

## Agent notes

If you are an AI assistant using these tools:

- Patch numbers: `0` = the temporary patch (what is playing), `1`-`99` = User U01-U99. The presets P01-P70 are
  read-only; `src/sy300_mcp/data/presets.json` has their names and descriptions.
- Before you change anything, read the patch first (`sy300_patch` or `sy300_explain`) and use the values in the form
  it shows them.
- Prefer temporary-patch edits; the user listens, then decides whether to store. Never store without the user asking.
  Pass the `confirm_token` back only after the user has agreed to overwrite that patch.
- A store into a non-scratch patch fails with a message about `profile.json`. Tell the user. Don't edit the profile
  yourself unless they ask you to.
- `sy300_find`, `sy300_compare(..., backup=)` and `sy300_midi_map(all_patches=True)` work on the newest backup.
  Run `sy300_backup()` first if there is none.
- Exhaustive how-tos for every SY-300 function (playing, every block, the blender, hold, controllers, quick knobs,
  SYSTEM, MIDI) are in [`docs/recipes.md`](docs/recipes.md).

## How the map was made

The address map is extracted from BOSS's published **SY-300 MIDI Implementation** by
[`tools/extract_map.py`](tools/extract_map.py) into `src/sy300_mcp/data/memory_map.json`. The document truncates
about 100 long value lists; these are completed from lists of the same parameter kind. The **assign TARGET numbers**
are not in the documents: they were inferred from real patches and checked against 159 stored assigns. Details are
in [`docs/notes.md`](docs/notes.md).

Roland format: `F0 41 10 00 00 00 13 cmd aa aa aa aa [data | size] checksum F7`, cmd `11` = RQ1, `12` = DT1.

| Address | Contents |
|---|---|
| `00 00 00 00` | Setup |
| `10 00 00 00` | System (Common, CTL, PCMAP) |
| `20 00 00 00` | Temporary patch (what is playing) |
| `20 04 00 00` + (n-1) x 4 in the second byte | User patch n (U99 = `23 0C`) |
| `30 00 00 00` | SYSTEMP (SY-300 on / off, USB audio routing, BLENDER, assign presets) |

Each patch holds these blocks: Common, CTL, Synth/Fx Chain, OSC Common, OSC1-3 and FX1-4. Each FX block keeps the
settings of every FX type.

## Manuals

BOSS's SY-300 Owner's Manual, Parameter Guide and MIDI Implementation are free downloads from the SY-300 support
page on [boss.info](https://www.boss.info/global/products/sy-300/). They aren't included here. To give an assistant
the manuals as context, or to re-run the map extractor, convert them to text with poppler's `pdftotext`:

```bash
python3 tools/manual_text.py SY-300_MIDI_Imple_e02.pdf          # writes SY-300_MIDI_Imple_e02.txt
.venv/bin/python tools/extract_map.py SY-300_MIDI_Imple_e02.txt  # rebuilds data/memory_map.json
```

## Repository layout

```
src/sy300_mcp/server.py       the MCP tools
src/sy300_mcp/transport.py    ALSA raw MIDI port, port lock, the write filter
src/sy300_mcp/device.py       identity, RQ1 reads, decoded patches / system
src/sy300_mcp/memory_map.py   the map: decode / display values, assign targets
src/sy300_mcp/writes.py       temporary-patch writes, the store gate, the EMPTY patch
src/sy300_mcp/build.py        a patch from a spec
src/sy300_mcp/explain.py      a patch in words
src/sy300_mcp/controls.py     controllers as they act; quick knobs; blender
src/sy300_mcp/midi.py         the MIDI implementation, CC maps and plans
src/sy300_mcp/rig.py          effects-loop and MIDI-control checks, program change plans
src/sy300_mcp/data/           memory_map.json (the address map), presets.json (P01-P70 names)
tools/extract_map.py          MIDI Implementation text -> memory_map.json
tools/manual_text.py          PDF manual -> column-ordered text for LLMs
tools/free_patches.py         mark patches as scratch and wipe them to EMPTY (gated, backed up)
docs/recipes.md               every SY-300 function and the tool or panel steps for it
docs/notes.md                 how the SysEx was mapped and checked
```

## License

MIT (see [LICENSE](LICENSE)). BOSS, Roland and SY-300 are trademarks of Roland Corporation; this project is not
affiliated with or endorsed by Roland.
