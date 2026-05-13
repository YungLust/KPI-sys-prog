"""storage.py — raw block-level I/O for the virtual disk."""

import os

SECTOR = 512  # bytes per block


def init_image(path: str, num_blocks: int) -> None:
    """Create a blank disk image of exactly num_blocks * SECTOR bytes."""
    with open(path, "wb") as fh:
        fh.truncate(num_blocks * SECTOR)


class BlockDevice:
    """Wraps a flat binary file as an array of fixed-size blocks."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._fh = open(path, "r+b")
        self._fh.seek(0, os.SEEK_END)
        raw_size = self._fh.tell()
        if raw_size % SECTOR:
            raise ValueError(f"image size {raw_size} is not a multiple of {SECTOR}")
        self.num_blocks = raw_size // SECTOR

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def get(self, blk: int) -> bytes:
        """Return exactly SECTOR bytes for block *blk*."""
        self._check(blk)
        self._fh.seek(blk * SECTOR)
        chunk = self._fh.read(SECTOR)
        # pad if the file ended early (shouldn't happen on a properly sized image)
        return chunk.ljust(SECTOR, b"\x00")

    def put(self, blk: int, payload: bytes) -> None:
        """Write *payload* (≤ SECTOR bytes) to block *blk*, zero-padding as needed."""
        self._check(blk)
        if len(payload) > SECTOR:
            raise ValueError("payload larger than one sector")
        data = payload.ljust(SECTOR, b"\x00")
        self._fh.seek(blk * SECTOR)
        self._fh.write(data)
        self._fh.flush()

    def release(self) -> None:
        self._fh.close()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _check(self, blk: int) -> None:
        if not (0 <= blk < self.num_blocks):
            raise IndexError(f"block {blk} out of range (disk has {self.num_blocks})")
