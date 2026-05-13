"""cli.py — interactive shell for the MFS1 filesystem."""

import shlex
import sys

from volume import Volume, mkfs


# ------------------------------------------------------------------
# Formatting helpers
# ------------------------------------------------------------------

def _hex_view(data: bytes) -> str:
    if not data:
        return "(empty)"
    rows = []
    for row_start in range(0, len(data), 16):
        chunk   = data[row_start : row_start + 16]
        hex_col = " ".join(f"{b:02x}" for b in chunk)
        asc_col = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        rows.append(f"{row_start:08x}  {hex_col:<47}  {asc_col}")
    return "\n".join(rows)


# ------------------------------------------------------------------
# Shell class
# ------------------------------------------------------------------

class CLI:
    HELP_TEXT = """\
Commands
--------
  mkfs <n>               format disk with n inodes
  ls                     list files
  stat <name>            show file metadata
  create <name>          create a new empty file
  open <name>            open file, returns fd number
  close <fd>             close an open file descriptor
  seek <fd> <pos>        move the read/write cursor
  read <fd> <n>          read n bytes, display as hex
  write <fd> <n>         write n bytes (prompted on next line)
  link <existing> <new>  create a hard link
  unlink <name>          remove a directory entry
  truncate <name> <size> resize a file
  help                   show this message
  quit / exit            exit the shell
"""

    def __init__(self, image_path: str, total_blocks: int) -> None:
        self._path   = image_path
        self._blocks = total_blocks
        self._vol: Volume | None = None

    # ------------------------------------------------------------------
    # Lifecycle helpers
    # ------------------------------------------------------------------

    def _need_vol(self) -> Volume:
        if self._vol is None:
            try:
                self._vol = Volume(self._path)
            except (FileNotFoundError, ValueError) as exc:
                raise RuntimeError(f"volume not ready — run 'mkfs n' first ({exc})")
        return self._vol

    def _reload(self) -> None:
        if self._vol is not None:
            self._vol.close_volume()
            self._vol = None
        self._vol = Volume(self._path)

    # ------------------------------------------------------------------
    # Command handlers
    # ------------------------------------------------------------------

    def do_mkfs(self, args: list[str]) -> None:
        if len(args) != 1:
            raise ValueError("usage: mkfs <n_inodes>")
        n = int(args[0])
        if self._vol is not None:
            self._vol.close_volume()
            self._vol = None
        mkfs(self._path, n, self._blocks)
        self._reload()
        print(f"volume ready: {self._path} ({n} inodes, {self._blocks} blocks)")

    def do_ls(self, args: list[str]) -> None:
        if args:
            raise ValueError("usage: ls")
        entries = self._need_vol().list_files()
        if not entries:
            print("  (empty)")
        for name, nidx in entries:
            print(f"  {nidx:4d}  {name}")

    def do_stat(self, args: list[str]) -> None:
        (name,) = args
        for key, val in self._need_vol().info(name).items():
            print(f"  {key}: {val}")

    def do_create(self, args: list[str]) -> None:
        (name,) = args
        nidx = self._need_vol().create(name)
        print(f"created {name!r} (node {nidx})")

    def do_open(self, args: list[str]) -> None:
        (name,) = args
        fd = self._need_vol().open(name)
        print(fd)

    def do_close(self, args: list[str]) -> None:
        (fd,) = args
        self._need_vol().close(int(fd))

    def do_seek(self, args: list[str]) -> None:
        fd, pos = args
        self._need_vol().seek(int(fd), int(pos))

    def do_read(self, args: list[str]) -> None:
        fd, n = args
        data = self._need_vol().read(int(fd), int(n))
        print(f"read {len(data)} bytes:")
        print(_hex_view(data))

    def do_write(self, args: list[str]) -> None:
        fd, n = args
        n = int(n)
        raw = input("data> ").encode("utf-8")
        if len(raw) < n:
            raw += b"\x00" * (n - len(raw))
        else:
            raw = raw[:n]
        written = self._need_vol().write(int(fd), raw)
        print(f"wrote {written} bytes")

    def do_link(self, args: list[str]) -> None:
        src, dst = args
        self._need_vol().hardlink(src, dst)

    def do_unlink(self, args: list[str]) -> None:
        (name,) = args
        self._need_vol().unlink(name)

    def do_truncate(self, args: list[str]) -> None:
        name, size = args
        self._need_vol().truncate(name, int(size))

    def do_help(self, _args: list[str]) -> None:
        print(self.HELP_TEXT, end="")

    # ------------------------------------------------------------------
    # Dispatch table
    # ------------------------------------------------------------------

    _COMMANDS = {
        "mkfs":     do_mkfs,
        "ls":       do_ls,
        "stat":     do_stat,
        "create":   do_create,
        "open":     do_open,
        "close":    do_close,
        "seek":     do_seek,
        "read":     do_read,
        "write":    do_write,
        "link":     do_link,
        "unlink":   do_unlink,
        "truncate": do_truncate,
        "help":     do_help,
    }

    # ------------------------------------------------------------------
    # REPL
    # ------------------------------------------------------------------

    def run(self) -> None:
        # Try to open an existing image on startup
        try:
            self._vol = Volume(self._path)
        except (FileNotFoundError, ValueError):
            print(f"(image {self._path!r} not found or not formatted — run 'mkfs n')")

        while True:
            try:
                line = input("fs> ").strip()
            except EOFError:
                print()
                break

            if not line or line.startswith("#"):
                continue
            if line in ("quit", "exit"):
                break

            try:
                tokens = shlex.split(line)
            except ValueError as exc:
                print(f"parse error: {exc}")
                continue

            cmd, *rest = tokens
            handler = self._COMMANDS.get(cmd)
            if handler is None:
                print(f"unknown command {cmd!r}  (type 'help' for list)")
                continue

            try:
                handler(self, rest)
            except Exception as exc:  # noqa: BLE001
                print(f"error: {exc}", file=sys.stderr)

        if self._vol is not None:
            self._vol.close_volume()
