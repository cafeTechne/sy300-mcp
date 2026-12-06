"""Backups of the SY-300's 99 user patches (raw blocks, read-only): ~/.local/share/sy300-mcp/backups/<time>/Unn.json."""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path


def data_dir() -> Path:
    d = Path(os.environ.get("SY300_MCP_DATA", Path.home() / ".local/share/sy300-mcp"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def digest(blocks: dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for k, b in sorted(blocks.items()):
        h.update(k.encode() + bytes([len(b) % 256]) + b)
    return h.hexdigest()


def backup_patches(dev, patches=range(1, 100), out: Path | None = None, progress=None) -> Path:
    out = out or data_dir() / "backups" / time.strftime("%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for n in patches:
        raw = dev.patch_raw(n)
        name = raw["Common"][:16].decode("ascii", errors="replace").rstrip()
        rec = {"patch": n, "name": name, "blocks": {k: v.hex(" ") for k, v in raw.items()}, "sha256": digest(raw)}
        (out / f"U{n:02d}.json").write_text(json.dumps(rec, indent=1))
        manifest[f"U{n:02d}"] = {"name": name, "sha256": rec["sha256"]}
        if progress:
            progress(n, name)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return out


def list_backups() -> list[dict]:
    d = data_dir() / "backups"
    return [{"backup": m.parent.name, "patches": len(json.loads(m.read_text()))}
            for m in sorted(d.glob("*/manifest.json"))] if d.exists() else []


def load_backup_patch(backup: str, patch: int) -> dict[str, bytes]:
    rec = json.loads((data_dir() / "backups" / backup / f"U{patch:02d}.json").read_text())
    return {k: bytes.fromhex(v) for k, v in rec["blocks"].items()}
