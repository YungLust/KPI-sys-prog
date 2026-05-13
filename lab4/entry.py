"""entry.py — directory entry (dentry) encoding and validation."""

import struct

ENTRY_SIZE = 32
MAX_NAME   = 28          # bytes; leaves 4 bytes for the inode number

_FMT = f"<I{MAX_NAME}s"
assert struct.calcsize(_FMT) == ENTRY_SIZE

# inode number 0 is reserved to mark a slot as deleted / empty
_TOMBSTONE = 0


def encode(node_idx: int, name: str) -> bytes:
    raw = name.encode("ascii")
    if len(raw) > MAX_NAME:
        raise ValueError(f"name too long (limit {MAX_NAME} chars)")
    return struct.pack(_FMT, node_idx, raw)


def decode(blob: bytes) -> tuple[int, str]:
    node_idx, raw = struct.unpack(_FMT, blob)
    return node_idx, raw.rstrip(b"\x00").decode("ascii", errors="replace")


def alive(node_idx: int) -> bool:
    """Return True when the entry is not a tombstone."""
    return node_idx != _TOMBSTONE


def check_name(name: str) -> None:
    """Raise ValueError for names that cannot be stored safely."""
    if not name:
        raise ValueError("name must not be empty")
    encoded = name.encode("ascii", errors="replace")
    if len(encoded) > MAX_NAME:
        raise ValueError(f"name too long (limit {MAX_NAME} chars)")
    bad = {"/", "\x00"}
    for ch in name:
        if ch in bad or ord(ch) > 127:
            raise ValueError(f"forbidden character in name: {ch!r}")
