"""Compare the saved EFI options with Python's strict UTF-16LE and UTF-8 codecs."""

from random import Random
from struct import pack
import subprocess
import sys

BASE = 0x12001
LINE = 2048
REFUSED = 0xffff


def packet(data, expected, start=BASE, size=None, room=LINE):
    length = len(data) if size is None else size
    count = REFUSED if expected is None else len(expected)
    return pack("<QQHHH", start, length, len(data), room, count) + data + (expected or b"")


def cases():
    yield packet(b"", b"", start=0, room=0)
    yield packet(b"\0\0", b"", room=0)
    yield packet(b"", None)
    yield packet(b"\0\0", None, start=0)
    yield packet(b"\0\0", None, size=0)
    yield packet(b"\0\0", None, size=4)
    yield packet(b"\0\0", None, size=2**64 - 1)
    yield packet(b"x\0", b"x", start=2**64 - 2)
    yield packet(b"x\0", None, start=2**64 - 1)
    yield packet(b"x\0", None, room=0)
    # Even a larger destination cannot increase the boot record's limit.
    yield packet(("x" * (LINE - 1) + "é").encode("utf-16-le"), None, room=LINE + 1)
    for units in ((0, 0), (0, 65), (65, 0, 66), (0xd800,), (0xdc00,), (0xdfff, 0xd800),
                  (0xdbff, 0), (0xd800, 1), (0xd800, 0xdbff), (0xd800, 0xdc00, 0xdc00)):
        yield packet(pack("<" + "H" * len(units), *units), None)
    for width in (1, 2, 3, 4):
        char = ("x", "é", "界", "🗺")[width - 1]
        for n in (LINE - 1, LINE, LINE + 1):
            command = "a" * (n - width) + char
            for suffix in ("", "\0"):
                data = (command + suffix).encode("utf-16-le")
                yield packet(data, command.encode() if n <= LINE else None)
                yield packet(data, None, room=n - 1)
                yield packet(data[:-1], None)
    rng = Random(0x1227)
    for _ in range(512):
        values = [rng.randrange(1, 0x110000) for _ in range(rng.randrange(1, 40))]
        data = "".join(map(chr, values)).encode("utf-16-le", "surrogatepass")
        if rng.randrange(2):
            data += b"\0\0"
        try:
            expected = data.decode("utf-16-le").removesuffix("\0").encode()
        except UnicodeDecodeError:
            expected = None
        yield packet(data, expected)
    boundaries = (1, 0x7f, 0x80, 0x7ff, 0x800, 0xd7ff, 0xe000, 0xffff, 0x10000, 0x10ffff)
    command = "".join(map(chr, boundaries))
    yield packet(command.encode("utf-16-le"), command.encode(), room=len(command.encode()))
    # Every nonzero scalar, in batches that fit even at four bytes each.
    for first, stop in ((1, 0xd800), (0xe000, 0x110000)):
        for start in range(first, stop, LINE // 4):
            text = "".join(map(chr, range(start, min(start + LINE // 4, stop))))
            yield packet(text.encode("utf-16-le"), text.encode())
    for surrogate in range(0xd800, 0xe000):
        yield packet(pack("<HH", 65, surrogate), None)


def check(program, data, label):
    result = subprocess.run([program], input=data, timeout=30)
    if result.returncode:
        raise SystemExit(f"{label}: EFI options test exited {result.returncode}")


if __name__ == "__main__":
    samples = list(cases())
    check(sys.argv[1], b"".join(samples), "generated commands")
    print(f"Checked {len(samples)} EFI commands and refusals")
