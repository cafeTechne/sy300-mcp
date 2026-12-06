"""The SY-300 as a read-only device: identity, RQ1 reads, patches decoded by the published
address map (memory_map.py)."""
from __future__ import annotations

from sy300_mcp.memory_map import (PATCH_BLOCKS, active_fx, SYSTEM_BLOCKS, SYSTEMP_BLOCKS, add7, block_address, block_size, decode_block,
                                  patch_base)
from sy300_mcp.roland import IDENTITY_REQUEST, Identity, build_rq1, parse_dt1, parse_identity, to_bytes4
from sy300_mcp.transport import RawMidiTransport

MODEL_ID = bytes([0x00, 0x00, 0x00, 0x13])  # identity family 13 03 (HW 2026-12-01); the document's "Model ID 00 00 00 13"
DEVICE_ID = 0x10
CHUNK = 64


class SY300:
    def __init__(self, transport=None):
        self.t = transport or RawMidiTransport()

    def identity(self) -> Identity:
        return parse_identity(self.t.query(IDENTITY_REQUEST))

    def read(self, address: int, size: int) -> bytes:
        """RQ1 for `size` bytes, in chunks of CHUNK (each reply matched by address and checksum)."""
        out = bytearray()
        while len(out) < size:
            a = add7(address, len(out))
            n = min(CHUNK, size - len(out))
            try:
                _, data = parse_dt1(self.t.query(build_rq1(MODEL_ID, to_bytes4(a), n, DEVICE_ID)), MODEL_ID,
                                    to_bytes4(a))
            except ValueError:  # no answer at this address: the block ends
                break
            if not data:
                break
            out += data  # a short answer ends at an internal boundary (CTL: 62 bytes); go on from there
        return bytes(out)

    def current_patch_number(self) -> dict:
        b = self.read(0, 2)
        n = ((b[0] & 0x0F) << 4) | (b[1] & 0x0F)  # 0 - 168 (document): which 1-169 patch; user / preset split TBD
        return {"raw": b.hex(" "), "number": n + 1}

    def patch_name(self, patch: int = 0) -> str:
        return self.read(patch_base(patch), 16).decode("ascii", errors="replace").rstrip()

    def patch_names(self) -> dict[str, str]:
        return {f"U{n:02d}": self.patch_name(n) for n in range(1, 100)}

    def patch_raw(self, patch: int = 0) -> dict[str, bytes]:
        base = patch_base(patch)
        return {label: self.read(block_address(base, third), block_size(sec)) for label, sec, third in PATCH_BLOCKS}

    def patch(self, patch: int = 0, blocks: list[str] | None = None, all_fx_types: bool = False) -> dict:
        base = patch_base(patch)
        out = {}
        for label, sec, third in PATCH_BLOCKS:
            if blocks and label not in blocks:
                continue
            d = decode_block(sec, self.read(block_address(base, third), block_size(sec)))
            out[label] = d if all_fx_types or not label.startswith("FX") else active_fx(d)
        return out

    def system(self, blocks: list[str] | None = None) -> dict:
        out = {}
        for label, sec, third in SYSTEM_BLOCKS:
            if blocks and label not in blocks:
                continue
            out[label] = decode_block(sec, self.read(block_address(0x10 << 21, third), block_size(sec)))
        return out

    def systemp(self, blocks: list[str] | None = None) -> dict:
        """SYSTEMP (30 00 00 00): SY-300 on / off, USB audio routing, BLENDER, assign preset functions."""
        out = {}
        for label, sec, third in SYSTEMP_BLOCKS:
            if blocks and label not in blocks:
                continue
            out[label] = decode_block(sec, self.read(block_address(0x30 << 21, third), block_size(sec)))
        return out
