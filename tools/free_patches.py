#!/usr/bin/env python3
"""Free user patches: overwrite each with the EMPTY patch (writes.empty_patch) through the store gates (fresh
backup + token, verified block by block) and record them as scratch patches in profile.json.
Asks nothing: only run it on patches you mean to wipe (each gets its own backup first).
  .venv/bin/python tools/free_patches.py U01 U02 ...
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sy300_mcp.backup import data_dir  # noqa: E402
from sy300_mcp.device import SY300  # noqa: E402
from sy300_mcp.writes import empty_patch, store_patch  # noqa: E402

slots = [int(a.upper().lstrip("U")) for a in sys.argv[1:]]
prof = data_dir() / "profile.json"
p = json.loads(prof.read_text()) if prof.exists() else {}
p["scratch_patches"] = sorted(set(p.get("scratch_patches", [])) | set(slots))
p.setdefault("notes", []).append(f"{time.strftime('%Y-%m-%d')}: freed {', '.join(f'U{n:02d}' for n in slots)} "
                                 "-> EMPTY, scratch")
prof.write_text(json.dumps(p, indent=1))
d = SY300()
for n in slots:
    cur = d.patch_raw(n)
    name = cur["Common"][:16].decode("ascii", errors="replace").rstrip()
    if name == "EMPTY":
        print(f"U{n:02d} already EMPTY", flush=True)
        continue
    first = store_patch(d, n, empty_patch(cur))
    done = store_patch(d, n, empty_patch(cur), confirm=first["confirm_token"])
    after = d.patch_name(n)
    print(f"U{n:02d} {name!r} -> {after!r}: wrote {done['written_blocks']}, verified, backup {first['backup']}",
          flush=True)
print("done")
