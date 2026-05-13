"""inspect.py — print a hex dump of key metadata blocks from a disk image."""

import sys

SECTOR = 512
REGIONS = [
    (0, "superblock"),
    (1, "freemap   "),
    (2, "node table"),
]


def hex_dump(data: bytes, base_addr: int) -> None:
    for i in range(0, len(data), 16):
        chunk   = data[i : i + 16]
        hex_col = " ".join(f"{b:02x}" for b in chunk)
        asc_col = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        print(f"  {base_addr + i:08x}  {hex_col:<47}  {asc_col}")


def main(image_path: str) -> None:
    with open(image_path, "rb") as fh:
        for blk, label in REGIONS:
            fh.seek(blk * SECTOR)
            data = fh.read(64)
            print(f"--- block {blk}: {label} ---")
            hex_dump(data, blk * SECTOR)
            print()


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "disk.img"
    main(path)
