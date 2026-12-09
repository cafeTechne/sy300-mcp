"""ALSA RawMIDI transport for the SY-300's USB MIDI port.

query() is read-only by construction (only the identity request and RQ1 reads). write() is the single write path:
DT1 into the patches only (write_allowed); what may be written is gated in writes.py. One process
owns the port at a time (an advisory flock in /tmp).
"""
from __future__ import annotations

import fcntl
import os
import re
import select
import subprocess
import time
from contextlib import contextmanager
from typing import Iterator, Optional

from sy300_mcp.roland import IDENTITY_REQUEST, RQ1


class PortBusyError(RuntimeError):
    pass


class WriteRefusedError(RuntimeError):
    pass


def find_port(name: str = "SY-300") -> Optional[str]:
    """The first ALSA rawmidi port whose name contains `name` (from `amidi -l`), e.g. 'hw:4,0,0'."""
    try:
        out = subprocess.run(["amidi", "-l"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[1].startswith("hw:") and name in parts[2]:
            return parts[1]
    return None


def dev_path(port: str) -> str:
    m = re.fullmatch(r"hw:(\d+),(\d+)(?:,(\d+))?", port)
    if not m:
        raise ValueError(f"not an ALSA hw port: {port}")
    return f"/dev/snd/midiC{m.group(1)}D{m.group(2)}"


REALTIME = frozenset({0xF8, 0xF9, 0xFA, 0xFB, 0xFC, 0xFD, 0xFE, 0xFF})


def strip_realtime(b: bytes) -> bytes:
    """Remove MIDI realtime bytes (clock F8, active sensing FE, ...): they may appear anywhere, even inside a SysEx
    reply (the SY-300 streams clock when a tempo-based patch is loaded, 2026-12-01)."""
    return bytes(x for x in b if x not in REALTIME)


def is_read_only_message(msg: bytes) -> bool:
    return msg == IDENTITY_REQUEST or (len(msg) > 8 and msg[0] == 0xF0 and msg[1] == 0x41 and msg[7] == RQ1)


USB_ROUTING_ADDRESS = bytes([0x30, 0x00, 0x00, 0x01])  # SYSTEMP Common "Usb Audio Routing" (0-3)
# System CTL "CTL2 Down Or CTL" / "CTL3 Up Or CTL" (0 = PATCH DOWN / UP, 1 = CTL2 / CTL3): the role of the two
# footswitches, a stored System setting the owner may switch with writes.set_switch_roles
SWITCH_ROLE_ADDRESSES = (bytes([0x10, 0x00, 0x08, 0x00]), bytes([0x10, 0x00, 0x08, 0x01]))
# System Common "MIDI Rx Channel" (0-15 = CH.1-16) and "MIDI Omni Mode" (0-1): which MIDI channel the unit obeys,
# a stored System setting the owner may set with writes.set_midi_receive
MIDI_RX_ADDRESS = bytes([0x10, 0x00, 0x00, 0x27])
MIDI_OMNI_ADDRESS = bytes([0x10, 0x00, 0x00, 0x28])


def write_allowed(msg: bytes) -> tuple[bool, str]:
    """A DT1 the write path may send: Roland, the SY-300's model id, command DT1, and an address
    inside the temporary patch (20 00 xx xx) or User 1-99 (20 04 .. 23 0F). Never Setup; of SYSTEMP only the one
    byte "Usb Audio Routing" (30 00 00 01, value 0-3: a run-time setting the unit resets to STANDARD at power-on;
    RE-SYNTH lets a computer re-amp a dry take through a patch); of System only the two footswitch roles (10 00 08
    00 / 01, value 0-1: PATCH DOWN / UP or CTL2 / CTL3) and the MIDI receive channel / omni mode (10 00 00 27: 0-15,
    10 00 00 28: 0-1), one byte each."""
    if len(msg) < 15 or msg[0] != 0xF0 or msg[1] != 0x41 or msg[-1] != 0xF7:
        return False, "not a Roland SysEx message"
    if bytes(msg[3:7]) != bytes([0, 0, 0, 0x13]) or msg[7] != 0x12:
        return False, "not an SY-300 DT1"
    if bytes(msg[8:12]) == USB_ROUTING_ADDRESS:
        if len(msg) == 15 and msg[12] <= 3:
            return True, ""
        return False, "Usb Audio Routing takes exactly one byte, 0-3"
    for addr, top in ((MIDI_RX_ADDRESS, 15), (MIDI_OMNI_ADDRESS, 1)):
        if bytes(msg[8:12]) == addr:
            if len(msg) == 15 and msg[12] <= top:
                return True, ""
            return False, f"this MIDI setting takes exactly one byte, 0-{top}"
    if bytes(msg[8:12]) in SWITCH_ROLE_ADDRESSES:
        if len(msg) == 15 and msg[12] <= 1:
            return True, ""
        return False, "a footswitch role takes exactly one byte, 0-1"
    idx = msg[8] * 128 + msg[9]
    if not 0x20 * 128 <= idx <= 0x20 * 128 + 4 * 99 + 3:
        return False, f"address {msg[8]:02X} {msg[9]:02X} .. is outside the patches (20 00 - 23 0F)"
    if msg[10] > 0x57:
        return False, f"third byte {msg[10]:02X}: past the last patch block (FX4 at 50)"
    return True, ""


LOCK_WAIT = 10.0  # seconds to wait for the port lock (reads hold it for well under a second)


@contextmanager
def port_lock(port: str) -> Iterator[None]:
    path = f"/tmp/sy300_mcp_midi_{re.sub(r'[^A-Za-z0-9_-]+', '_', port)}.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o666)
    try:
        deadline = time.monotonic() + LOCK_WAIT  # another tool / backup holds it for one read: wait, then give up
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                if time.monotonic() >= deadline:
                    raise PortBusyError(f"SY-300 port {port} is locked by another sy300-mcp process") from exc
                time.sleep(0.02)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


class RawMidiTransport:
    def __init__(self, port: Optional[str] = None):
        self.port = port or find_port() or ""
        if not self.port:
            raise RuntimeError("SY-300 not found (amidi -l shows no 'SY-300' port): is it connected by USB?")
        self.path = dev_path(self.port)

    timeout = 1.5
    QUIET = 0.25  # long multi-DT1 answers (block 70) arrive over ~100 ms+; shorter left replies behind

    def write(self, msg: bytes) -> None:
        """Send one DT1 (the only way a write leaves this process); refused unless write_allowed. No reply."""
        ok, why = write_allowed(msg)
        if not ok:
            raise WriteRefusedError(f"refused: {why}: {msg.hex(' ')}")
        with port_lock(self.port):
            fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
            try:
                os.write(fd, msg)
                time.sleep(0.05)  # let the unit take it before the next message
            finally:
                os.close(fd)

    def query(self, msg: bytes, timeout: float | None = None) -> bytes:
        timeout = timeout or self.timeout
        """Send one read-only message and return the bytes received until the reply's F7."""
        if not is_read_only_message(msg):
            raise WriteRefusedError(f"refused (query is read-only; writes go through write()): {msg.hex(' ')}")
        with port_lock(self.port):
            fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
            try:
                t0 = time.monotonic()  # drain stale bytes (bounded: MIDI clock never stops)
                while time.monotonic() - t0 < 0.3 and select.select([fd], [], [], 0)[0] and os.read(fd, 4096):
                    pass
                os.write(fd, msg)
                # a read across a block boundary is answered by several DT1 messages (2026-12-01): keep reading
                # until the line is quiet for QUIET seconds after the first complete message, so no reply is left
                # behind for the next query
                buf, deadline, quiet_at = bytearray(), time.monotonic() + timeout, None
                while time.monotonic() < deadline:
                    if select.select([fd], [], [], 0.02)[0]:
                        chunk = strip_realtime(os.read(fd, 4096))
                        if not chunk:  # only clock / active sensing: not activity
                            if quiet_at is not None and time.monotonic() >= quiet_at:
                                break
                            continue
                        buf += chunk
                        start = buf.find(0xF0)
                        if start >= 0 and buf.find(0xF7, start) > 0:
                            quiet_at = time.monotonic() + self.QUIET
                    elif quiet_at is not None and time.monotonic() >= quiet_at:
                        break
                return bytes(buf)
            finally:
                os.close(fd)
