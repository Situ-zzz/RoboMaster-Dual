"""The 22-byte RC input frame used by RoboMasterClient 12.0.0.213.

This is the PC-to-remote USB frame, not the receiver's 18-byte DBUS frame.
See docs/PROTOCOL.md for the reverse-engineering evidence.
"""

from dataclasses import dataclass
from enum import IntFlag
import struct


class Key(IntFlag):
    W = 1 << 0
    S = 1 << 1
    A = 1 << 2
    D = 1 << 3
    SHIFT = 1 << 4
    CTRL = 1 << 5
    Q = 1 << 6
    E = 1 << 7
    R = 1 << 8
    F = 1 << 9
    G = 1 << 10
    Z = 1 << 11
    X = 1 << 12
    C = 1 << 13
    V = 1 << 14
    B = 1 << 15


KEY_NAMES = tuple(key.name for key in Key)
FRAME_SIZE = 22
PAYLOAD = struct.Struct("<hhhBBHH")
PREFIX = b"\x00\x00\x00\x20"  # sequence=0, command=0x2000
DEFAULT_BAUD = 961200  # This unusual value is present in the original daemon.
DEFAULT_RATE = 1000 / 33


def _table(poly: int, bits: int) -> tuple[int, ...]:
    values = []
    for value in range(256):
        for _ in range(8):
            value = (value >> 1) ^ (poly if value & 1 else 0)
        values.append(value & ((1 << bits) - 1))
    return tuple(values)


_CRC8 = _table(0x8C, 8)
_CRC16 = _table(0x8408, 16)


def crc8(data: bytes) -> int:
    value = 0x77
    for byte in data:
        value = _CRC8[value ^ byte]
    return value


def crc16(data: bytes) -> int:
    value = 0x1862
    for byte in data:
        value = (value >> 8) ^ _CRC16[(value ^ byte) & 0xFF]
    return value


@dataclass(frozen=True, slots=True)
class InputState:
    mouse_x: int = 0
    mouse_y: int = 0
    mouse_z: int = 0
    left: int = 0
    right: int = 0
    keyboard: int = 0

    def __post_init__(self) -> None:
        for name in ("mouse_x", "mouse_y", "mouse_z"):
            value = getattr(self, name)
            if not isinstance(value, int) or not -32768 <= value <= 32767:
                raise ValueError(f"{name} must be a signed 16-bit integer")
        for name in ("left", "right"):
            if not isinstance(getattr(self, name), int) or getattr(self, name) not in (0, 1):
                raise ValueError(f"{name} must be 0 or 1")
        if not isinstance(self.keyboard, int) or not 0 <= self.keyboard <= 0xFFFF:
            raise ValueError("keyboard must be an unsigned 16-bit integer")

    @property
    def keys(self) -> list[str]:
        return [key.name for key in Key if self.keyboard & key]


NEUTRAL = InputState()


def encode(state: InputState) -> bytes:
    header = b"\x5A\x10\x01"
    message = header + bytes((crc8(header),)) + PREFIX + PAYLOAD.pack(
        state.mouse_x, state.mouse_y, state.mouse_z,
        state.left, state.right, state.keyboard, 0,
    )
    return message + struct.pack("<H", crc16(message))


def decode(frame: bytes) -> InputState:
    if len(frame) != FRAME_SIZE:
        raise ValueError(f"RC frame must be {FRAME_SIZE} bytes")
    if frame[:3] != b"\x5A\x10\x01":
        raise ValueError("wrong frame header, payload length or protocol version")
    if crc8(frame[:3]) != frame[3]:
        raise ValueError("CRC8 mismatch")
    if crc16(frame[:-2]) != int.from_bytes(frame[-2:], "little"):
        raise ValueError("CRC16 mismatch")
    if frame[4:8] != PREFIX:
        raise ValueError("wrong sequence or command; expected sequence 0, command 0x2000")
    x, y, z, left, right, keys, reserved = PAYLOAD.unpack(frame[8:20])
    if reserved:
        raise ValueError("reserved field must be zero")
    return InputState(x, y, z, left, right, keys)
