"""Roland SysEx helpers (model-agnostic: the scheme Roland / BOSS units share).

RQ1 (read request, command 11h) and DT1 (data set / reply, 12h): F0 41 <dev> <model id x4> <cmd> <address x4>
<size x4 | data> <checksum> F7, checksum = (128 - sum(address + size|data) % 128) % 128.
Identity request (universal): F0 7E 7F 06 01 F7 -> F0 7E <dev> 06 02 41 <family lsb msb> <number lsb msb> <rev x4> F7.
For BOSS units the model id is 00 00 00 <family lsb>: the SY-300 answers the identity request with family 13 03
and RQ1 with model id 00 00 00 13 is answered by DT1 (checked on the unit).
"""
from __future__ import annotations

from dataclasses import dataclass

ROLAND = 0x41
RQ1, DT1 = 0x11, 0x12
IDENTITY_REQUEST = bytes([0xF0, 0x7E, 0x7F, 0x06, 0x01, 0xF7])


def checksum(body: bytes) -> int:
    return (128 - sum(body) % 128) % 128


def to_bytes4(n: int) -> bytes:
    """An address or size as four 7-bit bytes (Roland base-128)."""
    if not 0 <= n < 128 ** 4:
        raise ValueError(f"{n} does not fit four 7-bit bytes")
    return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F])


def from_bytes4(b: bytes) -> int:
    return (b[0] << 21) | (b[1] << 14) | (b[2] << 7) | b[3]


def build_rq1(model: bytes, address: bytes, size: int, device_id: int = 0x10) -> bytes:
    body = bytes(address) + to_bytes4(size)
    return bytes([0xF0, ROLAND, device_id, *model, RQ1, *body, checksum(body), 0xF7])


@dataclass(frozen=True)
class Identity:
    device_id: int
    manufacturer: int
    family_code: int
    family_number: int
    revision: tuple[int, int, int, int]

    @property
    def model_id(self) -> bytes:
        """The RQ1 / DT1 model id that BOSS units derive from the family code."""
        return bytes([0, 0, 0, self.family_code & 0x7F])


def parse_identity(raw: bytes) -> Identity:
    i = raw.find(bytes([0xF0, 0x7E]))
    m = raw[i:]
    if i < 0 or len(m) < 15 or m[3:5] != bytes([0x06, 0x02]):
        raise ValueError(f"not an identity reply: {raw.hex(' ')}")
    return Identity(device_id=m[2], manufacturer=m[5], family_code=m[6] | (m[7] << 8),
                    family_number=m[8] | (m[9] << 8), revision=tuple(m[10:14]))


def parse_dt1(raw: bytes, model: bytes, address: bytes | None = None) -> tuple[bytes, bytes]:
    """(address, data) of the first DT1 for `model` in `raw` (at `address` when given: a read across a block
    boundary returns several DT1 messages); the checksum is verified."""
    head = bytes([0xF0, ROLAND])
    i = 0
    while (i := raw.find(head, i)) >= 0:
        end = raw.find(0xF7, i)
        m = raw[i:end + 1]
        if len(m) >= 14 and m[3:7] == model and m[7] == DT1 and (address is None or m[8:12] == address):
            addr, data, cs = m[8:12], m[12:-2], m[-2]
            if checksum(addr + data) != cs:
                raise ValueError(f"DT1 checksum mismatch: {m.hex(' ')}")
            return addr, data
        i = end + 1 if end > 0 else len(raw)
    raise ValueError(f"no DT1 reply in: {raw.hex(' ')}")


def from_nibbles(b: bytes) -> int:
    """Roland nibbled value: each byte carries 4 bits, most significant first (06 07 -> 0x67 = 103)."""
    v = 0
    for x in b:
        v = (v << 4) | (x & 0x0F)
    return v


def build_dt1(model: bytes, address: bytes, data: bytes, device_id: int = 0x10) -> bytes:
    """DT1 (data set): the write message. Only transport.RawMidiTransport.write sends these, after its checks."""
    if any(b > 0x7F for b in data):
        raise ValueError("SysEx data bytes are 7-bit")
    body = bytes(address) + bytes(data)
    return bytes([0xF0, ROLAND, device_id, *model, DT1, *body, checksum(body), 0xF7])
