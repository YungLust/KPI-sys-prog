"""freemap.py — bit-array free-space map stored across one or more blocks."""

from storage import SECTOR, BlockDevice


class FreeMap:
    """
    Persistent bit-array: bit *i* is 1 if the corresponding resource is in use.

    Parameters
    ----------
    dev        : underlying BlockDevice
    blk_start  : first block that holds the map data
    map_blocks : number of blocks reserved for map data
    capacity   : total number of trackable bits (e.g. total disk blocks)
    """

    def __init__(
        self,
        dev: BlockDevice,
        blk_start: int,
        map_blocks: int,
        capacity: int,
    ) -> None:
        self._dev = dev
        self._start = blk_start
        self._span = map_blocks
        self._cap = capacity

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def occupied(self, idx: int) -> bool:
        blk, byte_pos, bit_pos = self._split(idx)
        return bool((self._dev.get(blk)[byte_pos] >> bit_pos) & 1)

    def mark(self, idx: int) -> None:
        blk, byte_pos, bit_pos = self._split(idx)
        buf = bytearray(self._dev.get(blk))
        buf[byte_pos] |= 1 << bit_pos
        self._dev.put(blk, bytes(buf))

    def release(self, idx: int) -> None:
        blk, byte_pos, bit_pos = self._split(idx)
        buf = bytearray(self._dev.get(blk))
        buf[byte_pos] &= (~(1 << bit_pos)) & 0xFF
        self._dev.put(blk, bytes(buf))

    def claim_free(self) -> int:
        """Find the first unset bit, set it, and return its index.  Returns -1 if full."""
        for rel in range(self._span):
            raw = self._dev.get(self._start + rel)
            for byte_idx, byte_val in enumerate(raw):
                if byte_val == 0xFF:
                    continue
                for bit in range(8):
                    candidate = (rel * SECTOR + byte_idx) * 8 + bit
                    if candidate >= self._cap:
                        return -1
                    if not (byte_val >> bit) & 1:
                        self.mark(candidate)
                        return candidate
        return -1

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _split(self, idx: int) -> tuple[int, int, int]:
        """Return (absolute_block, byte_offset_in_block, bit_position)."""
        if not (0 <= idx < self._cap):
            raise IndexError(f"freemap index {idx} out of range")
        flat_byte = idx >> 3
        return (
            self._start + flat_byte // SECTOR,
            flat_byte % SECTOR,
            idx & 7,
        )
