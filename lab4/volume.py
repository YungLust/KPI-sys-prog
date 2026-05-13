"""volume.py — filesystem core: format, mount, and all file operations."""

import struct

from entry import (
    ENTRY_SIZE,
    MAX_NAME,
    alive,
    check_name,
    decode,
    encode,
)
from freemap import FreeMap
from node import (
    NUM_DIRECT,
    NODE_BYTES,
    PTR_PER_BLK,
    KIND_DIR,
    KIND_EMPTY,
    KIND_FILE,
    Node,
    NodeTable,
)
from storage import SECTOR, BlockDevice, init_image

# ------------------------------------------------------------------
# Superblock constants
# ------------------------------------------------------------------

_STAMP   = b"MFS1"       # magic bytes that identify a formatted volume
_ROOT    = 0             # root directory always lives at node index 0
_MAX_FDS = 64            # max simultaneously open file descriptors

_SB_FMT  = "<4s9I"
_SB_BYTES = struct.calcsize(_SB_FMT)


# ------------------------------------------------------------------
# mkfs — lay out a fresh filesystem
# ------------------------------------------------------------------

def mkfs(path: str, num_nodes: int, total_blocks: int) -> None:
    """Initialise a new filesystem image at *path*."""
    if num_nodes < 1:
        raise ValueError("need at least one node")

    init_image(path, total_blocks)

    # Calculate region sizes
    map_blocks  = (total_blocks + SECTOR * 8 - 1) // (SECTOR * 8)
    node_blocks = (num_nodes * NODE_BYTES + SECTOR - 1) // SECTOR

    map_start  = 1                       # block 0 is the superblock
    node_start = map_start + map_blocks
    data_start = node_start + node_blocks

    if data_start >= total_blocks:
        raise ValueError("disk too small for this many nodes")

    dev = BlockDevice(path)

    # --- write superblock ---
    sb = struct.pack(
        _SB_FMT,
        _STAMP,
        SECTOR,
        num_nodes,
        map_start,
        map_blocks,
        node_start,
        node_blocks,
        data_start,
        _ROOT,
        total_blocks,
    )
    dev.put(0, sb)

    # --- initialise freemap: mark all metadata blocks as used ---
    fmap = FreeMap(dev, map_start, map_blocks, total_blocks)
    for b in range(data_start):
        fmap.mark(b)

    # --- initialise node table ---
    ntbl = NodeTable(dev, node_start, num_nodes)
    root = Node()
    root.kind     = KIND_DIR
    root.refcount = 1
    ntbl.save(_ROOT, root)
    for i in range(1, num_nodes):
        ntbl.save(i, Node())

    dev.release()


# ------------------------------------------------------------------
# Volume — runtime filesystem object
# ------------------------------------------------------------------

class Volume:
    def __init__(self, path: str) -> None:
        self._dev = BlockDevice(path)
        fields = struct.unpack(_SB_FMT, self._dev.get(0)[:_SB_BYTES])
        stamp, blksz, num_nodes, map_start, map_blocks, node_start, node_blocks, data_start, root, total_blocks = fields

        if stamp != _STAMP:
            raise ValueError("unrecognised volume stamp — run mkfs first")
        if blksz != SECTOR:
            raise ValueError(f"sector size mismatch: got {blksz}, expected {SECTOR}")

        self._num_nodes  = num_nodes
        self._data_start = data_start
        self._root       = root
        self._fmap       = FreeMap(self._dev, map_start, map_blocks, total_blocks)
        self._ntbl       = NodeTable(self._dev, node_start, num_nodes)
        self._handles: dict[int, list[int]] = {}   # fd → [node_idx, position]

    def close_volume(self) -> None:
        self._dev.release()

    # ==================================================================
    # Internal block-mapping helpers
    # ==================================================================

    def _indirect_ptrs(self, blk: int) -> list[int]:
        if blk == 0:
            return [0] * PTR_PER_BLK
        return list(struct.unpack(f"<{PTR_PER_BLK}I", self._dev.get(blk)))

    def _save_indirect(self, blk: int, ptrs: list[int]) -> None:
        self._dev.put(blk, struct.pack(f"<{PTR_PER_BLK}I", *ptrs))

    def _resolve_block(self, node: Node, file_blk: int) -> int:
        """Translate a logical block index to a physical block number (0 = hole)."""
        if file_blk < NUM_DIRECT:
            return node.direct[file_blk]
        indirect_idx = file_blk - NUM_DIRECT
        if indirect_idx >= PTR_PER_BLK:
            raise ValueError("file too large")
        if node.indirect == 0:
            return 0
        return self._indirect_ptrs(node.indirect)[indirect_idx]

    def _resolve_or_alloc(self, nidx: int, node: Node, file_blk: int) -> int:
        """Like _resolve_block but allocates a real block if not yet present."""
        existing = self._resolve_block(node, file_blk)
        if existing:
            return existing

        phys = self._fmap.claim_free()
        if phys < 0:
            raise OSError("disk full")
        self._dev.put(phys, b"\x00" * SECTOR)

        if file_blk < NUM_DIRECT:
            node.direct[file_blk] = phys
            self._ntbl.save(nidx, node)
        else:
            iidx = file_blk - NUM_DIRECT
            if node.indirect == 0:
                ind_blk = self._fmap.claim_free()
                if ind_blk < 0:
                    self._fmap.release(phys)
                    raise OSError("disk full (no room for indirect block)")
                self._dev.put(ind_blk, b"\x00" * SECTOR)
                node.indirect = ind_blk
                self._ntbl.save(nidx, node)
            ptrs = self._indirect_ptrs(node.indirect)
            ptrs[iidx] = phys
            self._save_indirect(node.indirect, ptrs)

        return phys

    def _drop_block(self, nidx: int, node: Node, file_blk: int) -> None:
        """Free the physical block behind logical index *file_blk*."""
        if file_blk < NUM_DIRECT:
            phys = node.direct[file_blk]
            if phys:
                self._fmap.release(phys)
                node.direct[file_blk] = 0
                self._ntbl.save(nidx, node)
            return
        if not node.indirect:
            return
        ptrs = self._indirect_ptrs(node.indirect)
        iidx = file_blk - NUM_DIRECT
        if ptrs[iidx]:
            self._fmap.release(ptrs[iidx])
            ptrs[iidx] = 0
            self._save_indirect(node.indirect, ptrs)
            if all(p == 0 for p in ptrs):
                self._fmap.release(node.indirect)
                node.indirect = 0
                self._ntbl.save(nidx, node)

    def _release_node_blocks(self, nidx: int, node: Node) -> None:
        for i in range(NUM_DIRECT):
            if node.direct[i]:
                self._fmap.release(node.direct[i])
                node.direct[i] = 0
        if node.indirect:
            for p in self._indirect_ptrs(node.indirect):
                if p:
                    self._fmap.release(p)
            self._fmap.release(node.indirect)
            node.indirect = 0
        self._ntbl.save(nidx, node)

    # ==================================================================
    # Internal data read / write
    # ==================================================================

    def _fetch(self, node: Node, offset: int, length: int) -> bytes:
        if offset >= node.bytesize:
            return b""
        end = min(offset + length, node.bytesize)
        buf = bytearray()
        pos = offset
        while pos < end:
            blk_idx  = pos // SECTOR
            blk_off  = pos % SECTOR
            wanted   = min(SECTOR - blk_off, end - pos)
            phys = self._resolve_block(node, blk_idx)
            if phys:
                buf.extend(self._dev.get(phys)[blk_off : blk_off + wanted])
            else:
                buf.extend(b"\x00" * wanted)
            pos += wanted
        return bytes(buf)

    def _store(self, nidx: int, node: Node, offset: int, data: bytes) -> None:
        pos = offset
        src = 0
        while src < len(data):
            blk_idx = pos // SECTOR
            blk_off = pos % SECTOR
            chunk   = min(SECTOR - blk_off, len(data) - src)
            phys    = self._resolve_or_alloc(nidx, node, blk_idx)
            sector  = bytearray(self._dev.get(phys))
            sector[blk_off : blk_off + chunk] = data[src : src + chunk]
            self._dev.put(phys, bytes(sector))
            pos += chunk
            src += chunk
        if pos > node.bytesize:
            node.bytesize = pos
            self._ntbl.save(nidx, node)

    # ==================================================================
    # Directory helpers (flat root-only directory)
    # ==================================================================

    def _each_entry(self, dir_node: Node):
        """Yield (byte_offset, node_idx, name) for every slot in a directory."""
        for off in range(0, dir_node.bytesize, ENTRY_SIZE):
            raw = self._fetch(dir_node, off, ENTRY_SIZE)
            if len(raw) < ENTRY_SIZE:
                break
            nidx, name = decode(raw)
            yield off, nidx, name

    def _lookup(self, name: str) -> tuple[int, int] | None:
        """Return (offset, node_idx) for *name* in root, or None."""
        root = self._ntbl.load(_ROOT)
        for off, nidx, ename in self._each_entry(root):
            if alive(nidx) and ename == name:
                return off, nidx
        return None

    def _insert(self, name: str, nidx: int) -> None:
        check_name(name)
        if self._lookup(name):
            raise ValueError(f"{name!r} already exists")
        root = self._ntbl.load(_ROOT)
        # prefer to reuse a deleted slot
        for off, slot_nidx, _ in self._each_entry(root):
            if not alive(slot_nidx):
                self._store(_ROOT, root, off, encode(nidx, name))
                return
        # append at end
        self._store(_ROOT, root, root.bytesize, encode(nidx, name))

    def _remove_entry(self, name: str) -> int:
        hit = self._lookup(name)
        if not hit:
            raise FileNotFoundError(name)
        off, nidx = hit
        root = self._ntbl.load(_ROOT)
        self._store(_ROOT, root, off, encode(0, ""))
        return nidx

    # ==================================================================
    # Garbage-collection of nodes
    # ==================================================================

    def _node_in_use(self, nidx: int) -> bool:
        return any(st[0] == nidx for st in self._handles.values())

    def _maybe_gc(self, nidx: int) -> None:
        node = self._ntbl.load(nidx)
        if node.refcount == 0 and not self._node_in_use(nidx):
            self._release_node_blocks(nidx, node)
            node.kind = KIND_EMPTY
            self._ntbl.save(nidx, node)

    # ==================================================================
    # File-descriptor helpers
    # ==================================================================

    def _next_fd(self) -> int:
        for fd in range(_MAX_FDS):
            if fd not in self._handles:
                return fd
        raise OSError("too many open files")

    # ==================================================================
    # Public API
    # ==================================================================

    def info(self, name: str) -> dict:
        hit = self._lookup(name)
        if not hit:
            raise FileNotFoundError(name)
        _, nidx = hit
        node = self._ntbl.load(nidx)
        used = sum(1 for b in node.direct if b)
        if node.indirect:
            used += 1 + sum(1 for p in self._indirect_ptrs(node.indirect) if p)
        return {
            "name":        name,
            "node_idx":    nidx,
            "type":        "file" if node.kind == KIND_FILE else "dir",
            "ref_count":   node.refcount,
            "size_bytes":  node.bytesize,
            "blocks_used": used,
        }

    def list_files(self) -> list[tuple[str, int]]:
        root = self._ntbl.load(_ROOT)
        return [
            (name, nidx)
            for _, nidx, name in self._each_entry(root)
            if alive(nidx)
        ]

    def create(self, name: str) -> int:
        check_name(name)
        if self._lookup(name):
            raise ValueError(f"{name!r} already exists")
        nidx = self._ntbl.allocate(KIND_FILE)
        if nidx < 0:
            raise OSError("inode table full")
        node = self._ntbl.load(nidx)
        node.refcount = 1
        self._ntbl.save(nidx, node)
        self._insert(name, nidx)
        return nidx

    def open(self, name: str) -> int:
        hit = self._lookup(name)
        if not hit:
            raise FileNotFoundError(name)
        _, nidx = hit
        node = self._ntbl.load(nidx)
        if node.kind != KIND_FILE:
            raise IsADirectoryError(name)
        fd = self._next_fd()
        self._handles[fd] = [nidx, 0]
        return fd

    def close(self, fd: int) -> None:
        if fd not in self._handles:
            raise KeyError(f"unknown fd {fd}")
        nidx, _ = self._handles.pop(fd)
        self._maybe_gc(nidx)

    def seek(self, fd: int, pos: int) -> None:
        if fd not in self._handles:
            raise KeyError(f"unknown fd {fd}")
        if pos < 0:
            raise ValueError("position must be non-negative")
        self._handles[fd][1] = pos

    def read(self, fd: int, nbytes: int) -> bytes:
        if fd not in self._handles:
            raise KeyError(f"unknown fd {fd}")
        nidx, pos = self._handles[fd]
        node = self._ntbl.load(nidx)
        data = self._fetch(node, pos, nbytes)
        self._handles[fd][1] += nbytes
        return data

    def write(self, fd: int, data: bytes) -> int:
        if fd not in self._handles:
            raise KeyError(f"unknown fd {fd}")
        nidx, pos = self._handles[fd]
        node = self._ntbl.load(nidx)
        self._store(nidx, node, pos, data)
        self._handles[fd][1] += len(data)
        return len(data)

    def hardlink(self, existing: str, alias: str) -> None:
        check_name(alias)
        hit = self._lookup(existing)
        if not hit:
            raise FileNotFoundError(existing)
        _, nidx = hit
        node = self._ntbl.load(nidx)
        if node.kind != KIND_FILE:
            raise IsADirectoryError(existing)
        self._insert(alias, nidx)
        node.refcount += 1
        self._ntbl.save(nidx, node)

    def unlink(self, name: str) -> None:
        nidx = self._remove_entry(name)
        node = self._ntbl.load(nidx)
        node.refcount -= 1
        self._ntbl.save(nidx, node)
        self._maybe_gc(nidx)

    def truncate(self, name: str, new_size: int) -> None:
        if new_size < 0:
            raise ValueError("size must be non-negative")
        hit = self._lookup(name)
        if not hit:
            raise FileNotFoundError(name)
        _, nidx = hit
        node = self._ntbl.load(nidx)
        if node.kind != KIND_FILE:
            raise IsADirectoryError(name)
        if new_size < node.bytesize:
            first_drop = (new_size + SECTOR - 1) // SECTOR
            last_blk   = (node.bytesize - 1) // SECTOR
            for bidx in range(first_drop, last_blk + 1):
                self._drop_block(nidx, node, bidx)
                node = self._ntbl.load(nidx)   # re-read: _drop_block may update it
        node.bytesize = new_size
        self._ntbl.save(nidx, node)
