"""Pure-Python OSC 1.0 encoder & UDP sender for VRChat (zero external dependencies)."""

from __future__ import annotations

import socket
import struct
from typing import Any


def _pad4(data: bytes) -> bytes:
    """Pad an OSC null-terminated byte string to a 4-byte boundary."""
    data += b"\x00"
    rem = len(data) % 4
    if rem:
        data += b"\x00" * (4 - rem)
    return data


def encode_osc_message(address: str, *args: Any) -> bytes:
    """Encode an OSC 1.0 message packet supporting str, bool, int, and float arguments."""
    if not address.startswith("/"):
        address = "/" + address

    out = bytearray(_pad4(address.encode("utf-8")))
    tags = [","]
    payload = bytearray()

    for arg in args:
        if isinstance(arg, bool):
            tags.append("T" if arg else "F")
        elif isinstance(arg, int):
            tags.append("i")
            payload.extend(struct.pack(">i", arg))
        elif isinstance(arg, float):
            tags.append("f")
            payload.extend(struct.pack(">f", arg))
        else:
            tags.append("s")
            payload.extend(_pad4(str(arg).encode("utf-8")))

    out.extend(_pad4("".join(tags).encode("ascii")))
    out.extend(payload)
    return bytes(out)


def send_osc(address: str, *args: Any, host: str = "127.0.0.1", port: int = 9000) -> bytes:
    """Encode and transmit an OSC packet over UDP; returns raw bytes sent."""
    packet = encode_osc_message(address, *args)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(packet, (host, port))
    return packet


def send_vrchat_chatbox(
    text: str,
    immediate: bool = True,
    notify: bool = True,
    host: str = "127.0.0.1",
    port: int = 9000,
) -> str:
    """Send a sanitized message (max 144 chars, 9 lines) to VRChat's native OSC chatbox."""
    cleaned = " ".join(line.strip() for line in text.strip().splitlines()[:9])
    if len(cleaned) > 144:
        cleaned = cleaned[:141] + "..."
    send_osc("/chatbox/input", cleaned, bool(immediate), bool(notify), host=host, port=port)
    return cleaned


def send_vrchat_typing(is_typing: bool, host: str = "127.0.0.1", port: int = 9000) -> None:
    send_osc("/chatbox/typing", bool(is_typing), host=host, port=port)


def send_vrchat_parameter(
    param_name: str,
    value: Any,
    host: str = "127.0.0.1",
    port: int = 9000,
) -> tuple[str, Any]:
    """Set a VRChat avatar parameter (/avatar/parameters/<name>)."""
    clean_name = param_name.strip().lstrip("/")
    if clean_name.startswith("avatar/parameters/"):
        address = "/" + clean_name
    else:
        address = f"/avatar/parameters/{clean_name}"

    typed_val = _coerce_osc_value(value)
    send_osc(address, typed_val, host=host, port=port)
    return address, typed_val


def _coerce_osc_value(value: Any) -> bool | int | float | str:
    if isinstance(value, (bool, int, float)):
        return value
    s = str(value).strip()
    low = s.lower()
    if low in {"true", "on", "yes"}:
        return True
    if low in {"false", "off", "no"}:
        return False
    try:
        if "." in s:
            return float(s)
        return int(s)
    except ValueError:
        return s
