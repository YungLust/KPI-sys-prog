"""node.py — file-system nodes (inodes) and their on-disk table."""

import struct

from storage import SECTOR, BlockDevice

# ------------------------------------------------------------------
# On-disk inode layout
# ------------------------------------------------------------------

NODE_BYTES = 64          # bytes reserved per inode on disk
NUM_DIRECT = 12          # direct block pointers per inode
PTR_PER_BLK = SECTOR // 4  # 4-byte block numbers per indirect block

# inode type codes
KIND_EMPTY = 0
KIND_FILE  = 1
KIND_DIR   = 2

# Format: type(u8), refcount(u16), bytesize(u32), 12×direct(u32), indirect(u32)
_PACK_FMT = "<BHI12II"
_PACK_SZ  = struct.calcsize(_PACK_FMT)
assert _PACK_SZ <= NODE_BYTES


class Node:
    """In-memory representation of a single inode."""

    __slots__ = ("kind", "refcount", "bytesize", "direct", "indirect")

    def __init__(self) -> None:
        self.kind     : int       = KIND_EMPTY
        self.refcount : int       = 0
        self.bytesize : int       = 0
        self.direct   : list[int] = [0] * NUM_DIRECT
        self.indirect : int       = 0

    # ------------------------------------------------------------------

    def serialise(self) -> bytes:
        raw = struct.pack(
            _PACK_FMT,
            self.kind,
            self.refcount,
            self.bytesize,
            *self.direct,
            self.indirect,
        )
        return raw + b"\x00" * (NODE_BYTES - len(raw))

    @classmethod
    def deserialise(cls, blob: bytes) -> "Node":
        n = cls()
        vals = struct.unpack(_PACK_FMT, blob[:_PACK_SZ])
        n.kind     = vals[0]
        n.refcount = vals[1]
        n.bytesize = vals[2]
        n.direct   = list(vals[3 : 3 + NUM_DIRECT])
        n.indirect = vals[3 + NUM_DIRECT]
        return n


# ------------------------------------------------------------------
# Inode table
# ------------------------------------------------------------------

class NodeTable:
    """Persistent array of Node objects stored contiguously on disk."""

    def __init__(self, dev: BlockDevice, start: int, count: int) -> None:
        self._dev   = dev
        self._start = start
        self._count = count

    def load(self, idx: int) -> Node:
        blk, off = self._position(idx)
        return Node.deserialise(self._dev.get(blk)[off : off + NODE_BYTES])

    def save(self, idx: int, node: Node) -> None:
        blk, off = self._position(idx)
        buf = bytearray(self._dev.get(blk))
        buf[off : off + NODE_BYTES] = node.serialise()
        self._dev.put(blk, bytes(buf))

    def allocate(self, kind: int) -> int:
        """Return the index of a freshly initialised node, or -1 if none free."""
        for i in range(self._count):
            n = self.load(i)
            if n.kind == KIND_EMPTY:
                fresh = Node()
                fresh.kind     = kind
                fresh.refcount = 0
                fresh.bytesize = 0
                self.save(i, fresh)
                return i
        return -1

    # ------------------------------------------------------------------

    def _position(self, idx: int) -> tuple[int, int]:
        if not (0 <= idx < self._count):
            raise IndexError(f"node index {idx} out of range")
        offset = idx * NODE_BYTES
        return self._start + offset // SECTOR, offset % SECTOR
