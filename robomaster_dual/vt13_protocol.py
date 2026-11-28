"""VT13 RoboMaster 2025 control packets, matched to the supplied client.

USB video is separate: 2ca3:1020 interface 0, IN endpoint 0x81. These
DUML packets use the same device's interface-2 serial control channel.
"""

from dataclasses import dataclass
import struct
from .protocol import InputState, crc8

USB_VID = 0x2CA3
USB_PID = 0x1020
VIDEO_INTERFACE = 0
VIDEO_ENDPOINT = 0x81
CONTROL_INTERFACE = 2
CONTROL_BAUD = 961200
HEADER_SIZE = 11
MAX_PACKET_SIZE = 1023
INPUT_PACKET_SIZE = 26


def crc16(data: bytes) -> int:
    """DUML CRC16: reflected 0x8408, init 0x3692, no final xor."""
    value = 0x3692
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0x8408 if value & 1 else 0)
    return value


def _integer(value, name, maximum):
    if not isinstance(value, int) or not 0 <= value <= maximum:
        raise ValueError(f"{name} must be an integer in 0..{maximum}")
    return value


@dataclass(frozen=True, slots=True)
class DumlPacket:
    sender: int
    receiver: int
    sequence: int
    flags: int
    cmd_set: int
    cmd_id: int
    payload: bytes


def encode_packet(cmd_set: int, cmd_id: int, payload: bytes = b"", *,
                  receiver: int = 0x0E, sender: int = 0xAA,
                  seq: int = 0, ack: int = 0x40) -> bytes:
    """Build a version-1 DUML packet; sender/receiver are packed module bytes."""
    for name, value in (("cmd_set", cmd_set), ("cmd_id", cmd_id),
                        ("receiver", receiver), ("sender", sender), ("ack", ack)):
        _integer(value, name, 255)
    _integer(seq, "seq", 65535)
    if not isinstance(payload, (bytes, bytearray, memoryview)):
        raise ValueError("payload must be bytes")
    payload = bytes(payload)
    total = HEADER_SIZE + len(payload) + 2
    if total > MAX_PACKET_SIZE:
        raise ValueError("DUML payload exceeds 1010 bytes")
    head = struct.pack("<BH", 0x55, total | (1 << 10))
    message = head + bytes((crc8(head),)) + struct.pack(
        "<BBHBBB", sender, receiver, seq, ack, cmd_set, cmd_id) + payload
    return message + struct.pack("<H", crc16(message))


def decode_packet(frame: bytes) -> DumlPacket:
    """Check one complete incoming/outgoing DUML packet, including both CRCs."""
    if not isinstance(frame, (bytes, bytearray, memoryview)):
        raise ValueError("DUML packet must be bytes")
    frame = bytes(frame)
    if not HEADER_SIZE + 2 <= len(frame) <= MAX_PACKET_SIZE:
        raise ValueError("DUML packet must contain 13..1023 bytes")
    if frame[0] != 0x55:
        raise ValueError("DUML start byte must be 0x55")
    ver_len = int.from_bytes(frame[1:3], "little")
    if ver_len >> 10 != 1 or ver_len & 0x3FF != len(frame):
        raise ValueError("DUML version or packet length mismatch")
    if crc8(frame[:3]) != frame[3]:
        raise ValueError("DUML CRC8 mismatch")
    if crc16(frame[:-2]) != int.from_bytes(frame[-2:], "little"):
        raise ValueError("DUML CRC16 mismatch")
    sender, receiver, seq, flags, cmd_set, cmd_id = struct.unpack("<BBHBBB", frame[4:11])
    return DumlPacket(sender, receiver, seq, flags, cmd_set, cmd_id, frame[11:-2])


def encode_input(state: InputState, seq: int = 0, *, middle: bool = False) -> bytes:
    """Map current key/mouse state into the original 13-byte RC151 payload.

    The original input call always passes sequence zero. Each mouse button
    occupies two bits. Keyboard bytes are separated by the zero SSFN field.
    """
    if not isinstance(state, InputState):
        raise ValueError("state must be InputState")
    _integer(middle, "middle", 1)
    buttons = state.left | (state.right << 2) | (int(middle) << 4)
    payload = struct.pack("<BhhhBBHBB", 0, state.mouse_x, state.mouse_y,
                          state.mouse_z, buttons, state.keyboard & 0xFF,
                          0, state.keyboard >> 8, 0)
    return encode_packet(0x3F, 0x11, payload, receiver=0x06, seq=seq)


def encode_keyframe(request: bool = True, seq: int = 0) -> bytes:
    """Request/cancel an I-frame exactly as Video2025SerialPortThread does."""
    _integer(request, "request", 1)
    control = 0x24 if request else 0x04
    payload = struct.pack("<IBBBHB", 0, 0, control, 0, 0, control)
    return encode_packet(1, 1, payload, receiver=0x0E, seq=seq)
