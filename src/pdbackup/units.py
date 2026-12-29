"""Parsing and formatting of sizes and durations."""

import re

_SIZE_UNITS = {
    "B": 1,
    "KB": 1000,
    "MB": 1000**2,
    "GB": 1000**3,
    "TB": 1000**4,
    "KiB": 1024,
    "MiB": 1024**2,
    "GiB": 1024**3,
    "TiB": 1024**4,
}
_DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_size(text: str) -> int:
    match = re.fullmatch(r"(\d+) ?([KMGT]i?B|B)", text)
    if not match:
        raise ValueError(f"invalid size {text!r} (examples: 500MB, 20GiB)")
    return int(match[1]) * _SIZE_UNITS[match[2]]


def parse_duration(text: str) -> int:
    """Return seconds."""
    match = re.fullmatch(r"(\d+)([smhdw])", text)
    if not match:
        raise ValueError(f"invalid duration {text!r} (examples: 30s, 5m, 1h, 30d)")
    return int(match[1]) * _DURATION_UNITS[match[2]]


def format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TiB"
