"""main.py — entry point for the MFS1 filesystem shell."""

import argparse

from cli import CLI


def main() -> None:
    parser = argparse.ArgumentParser(description="MFS1 — minimal block-based filesystem")
    parser.add_argument("image", help="path to the disk image file")
    parser.add_argument(
        "--size",
        type=int,
        default=2048,
        metavar="BLOCKS",
        help="number of blocks for a new image (default: 2048 = 1 MiB)",
    )
    opts = parser.parse_args()
    CLI(opts.image, opts.size).run()


if __name__ == "__main__":
    main()
