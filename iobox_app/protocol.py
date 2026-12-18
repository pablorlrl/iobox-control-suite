"""Numato Lab USB Relay & GPIO ASCII serial protocol utilities.

Compliant with all Numato Lab USB Relay / GPIO models (2, 4, 8, 16, 32, 64-ch).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class CommandSpec:
    name: str
    arg_type: str  # "none", "channel", "id", "hex"
    expects_data: bool
    description: str


# Complete Numato Lab USB Relay & GPIO command set
COMMAND_SPECS: dict[str, CommandSpec] = {
    "ver": CommandSpec("ver", "none", True, "Read firmware version"),
    "reset": CommandSpec("reset", "none", False, "Reset all relays to OFF"),
    "id get": CommandSpec("id get", "none", True, "Read 8-character device ID"),
    "id set": CommandSpec("id set", "id", False, "Set 8-character device ID"),
    "relay on": CommandSpec("relay on", "channel", False, "Turn ON a single relay"),
    "relay off": CommandSpec("relay off", "channel", False, "Turn OFF a single relay"),
    "relay read": CommandSpec("relay read", "channel", True, "Read state of a single relay (on/off)"),
    "relay readall": CommandSpec("relay readall", "none", True, "Read all relay states as hex bitmask"),
    "relay writeall": CommandSpec("relay writeall", "hex", False, "Write all relay states via lowercase hex bitmask"),
    "gpio set": CommandSpec("gpio set", "channel", False, "Set a GPIO pin HIGH"),
    "gpio clear": CommandSpec("gpio clear", "channel", False, "Set a GPIO pin LOW"),
    "gpio read": CommandSpec("gpio read", "channel", True, "Read state of a single GPIO pin (0/1)"),
    "gpio readall": CommandSpec("gpio readall", "none", True, "Read all GPIO states as hex bitmask"),
    "gpio writeall": CommandSpec("gpio writeall", "hex", False, "Write masked GPIO outputs via lowercase hex"),
    "gpio iomask": CommandSpec("gpio iomask", "hex", False, "Select GPIO pins for bulk writeall/iodir (1=selected)"),
    "gpio iodir": CommandSpec("gpio iodir", "hex", False, "Set GPIO direction for masked pins (1=input, 0=output)"),
    "adc read": CommandSpec("adc read", "channel", True, "Read 10-bit ADC value (0-1023) on channel"),
}

OPERATIONS: list[str] = list(COMMAND_SPECS.keys())

# Supported board channel counts (0 = Auto / Unspecified)
CHANNEL_COUNT_OPTIONS: list[int] = [0, 2, 4, 8, 16, 32, 64]

# Single-char channel map used by Numato 16-ch (0-9, A-F) and 32-ch (0-9, A-V) boards
_SINGLE_CHAR_CHANNELS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
_CHANNEL_RE = re.compile(r"^([0-9A-Za-z]|[0-9]{2,3})$")


def format_channel_token(index: int, channel_count: int = 0) -> str:
    """Format a 0-based channel index into the Numato channel token.

    - 0-9: '0'..'9' (or 2-digit '00'..'09' for 64+ channel boards)
    - 10-31 on <=32-ch boards: 'A'..'V'
    - >=32 or 64-ch boards: 2-digit zero-padded decimal ('00'..'63')
    """
    if index < 0:
        raise ValueError(f"Channel index must be >= 0, got {index}")
    if channel_count >= 64:
        return f"{index:02d}"
    if index < len(_SINGLE_CHAR_CHANNELS) and (channel_count == 0 or channel_count <= 32):
        return _SINGLE_CHAR_CHANNELS[index]
    return f"{index:02d}"


def normalize_channel(channel: str) -> str:
    """Validate and normalize a user-entered Numato channel token.

    Accepts:
    - Single digit/letter: '0'-'9', 'A'-'V' (auto-uppercased)
    - 2- or 3-digit numeric padding: '00'-'63', '000'-'127' (for 64-ch / padded firmware)
    """
    ch = channel.strip()
    if not ch:
        raise ValueError("IO / Channel number is required.")
    if not _CHANNEL_RE.match(ch):
        raise ValueError(
            f"Invalid channel '{ch}'. Use 0-9, A-V (for 16/32-ch), or 00-63 (for 64-ch)."
        )
    if len(ch) == 1 and ch.isalpha():
        return ch.upper()
    return ch


def expected_hex_width(channel_count: int) -> Optional[int]:
    """Return required hex digit count for a board's channel count, or None if unknown."""
    if channel_count <= 0:
        return None
    # Numato 2/4/8-ch boards use 2 hex chars (1 byte); 16-ch uses 4; 32-ch uses 8; 64-ch uses 16.
    bytes_needed = max(1, math.ceil(channel_count / 8))
    return bytes_needed * 2


def normalize_hex_value(hex_val: str, channel_count: int = 0) -> str:
    """Validate and normalize a hex bitmask for Numato bulk commands.

    Numato firmware strictly requires lowercase hex characters.
    If channel_count is known (> 0), pads with leading zeros to match board width.
    """
    raw = hex_val.strip()
    if raw.lower().startswith("0x"):
        raw = raw[2:]
    if not raw or not _HEX_RE.match(raw):
        raise ValueError(f"Invalid hex value '{hex_val}'. Enter hexadecimal digits (e.g. ff, 00ff).")

    lowered = raw.lower()
    width = expected_hex_width(channel_count)
    if width is not None:
        if len(lowered) > width:
            raise ValueError(
                f"Hex value '{lowered}' is too wide for a {channel_count}-channel board "
                f"(max {width} hex characters)."
            )
        lowered = lowered.zfill(width)
    return lowered


def validate_device_id(id_str: str) -> str:
    """Validate Numato 8-character ASCII device ID for `id set`."""
    if len(id_str) != 8:
        raise ValueError(
            f"Numato device ID must be exactly 8 characters (got {len(id_str)})."
        )
    try:
        id_str.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("Numato device ID must contain only ASCII characters.") from exc
    return id_str


def build_command(
    op: str,
    io: str = "",
    id_str: str = "",
    hex_val: str = "",
    channel_count: int = 0,
) -> str:
    """Build and validate a Numato ASCII command string (without trailing \\r)."""
    spec = COMMAND_SPECS.get(op)
    if spec is None:
        raise ValueError(f"Unknown Numato operation: '{op}'")

    if spec.arg_type == "none":
        return spec.name
    if spec.arg_type == "channel":
        ch = normalize_channel(io)
        return f"{spec.name} {ch}"
    if spec.arg_type == "id":
        valid_id = validate_device_id(id_str)
        return f"{spec.name} {valid_id}"
    if spec.arg_type == "hex":
        valid_hex = normalize_hex_value(hex_val, channel_count=channel_count)
        return f"{spec.name} {valid_hex}"

    return spec.name


def parse_response(raw_bytes: bytes, sent_command: str) -> str:
    """Parse a Numato serial response, stripping command echo and '>' prompt.

    Typical Numato raw response:
        b'relay read 0\\r\\non\\r\\n>'
        b'relay on 0\\r\\n>'
    """
    text = raw_bytes.decode("ascii", errors="replace")
    # Normalize line breaks and split
    lines = [line.strip() for line in re.split(r"[\r\n]+", text)]
    cleaned: list[str] = []
    for line in lines:
        # Remove trailing/leading prompt markers
        stripped = line.strip(">").strip()
        if stripped:
            cleaned.append(stripped)

    # Strip echoed command if it's the first line
    sent_norm = sent_command.strip().lower()
    if cleaned and cleaned[0].lower() == sent_norm:
        cleaned.pop(0)

    if not cleaned:
        return "(OK)"
    return " | ".join(cleaned)


def decode_hex_bitmask(hex_response: str, channel_count: int = 0) -> Optional[list[bool]]:
    """Decode a hex bitmask (from `relay readall` / `gpio readall`) into per-channel booleans.

    Bit 0 = Channel 0, Bit 1 = Channel 1, etc.
    Returns None if the string is not valid hexadecimal.
    """
    token = hex_response.strip().split()[0] if hex_response.strip() else ""
    if token.lower().startswith("0x"):
        token = token[2:]
    if not token or not _HEX_RE.match(token):
        return None

    value = int(token, 16)
    num_bits = channel_count if channel_count > 0 else max(len(token) * 4, 8)
    return [bool((value >> i) & 1) for i in range(num_bits)]
