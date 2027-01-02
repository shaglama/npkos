#!/usr/bin/env python3
"""Compare counted USB strings with the strict UTF-16LE and UTF-8 codecs."""

import argparse
from struct import pack
import subprocess


def descriptor(payload):
    return bytes((2 + len(payload), 3)) + payload


def packet(data, expected, index=1, room=379, kind=1):
    size = 0xffff if expected is None else len(expected)
    return pack("<BBHHH", kind, index, len(data), room, size) + data + (expected or b"")


def languages():
    # Include a word in the surrogate range. Language IDs are opaque numbers.
    for ids in [(0x409,), (0x411, 0x409, 0xd800, 0x0411), range(1, 127)]:
        words = pack("<" + "H" * len(ids), *ids)
        data = descriptor(words)
        yield packet(data, words, index=0, kind=0)
        yield packet(data, None, index=0)
        for cut in range(len(data)):
            yield packet(data[:cut], None, index=0, kind=0)
    yield packet(descriptor(b""), None, index=0, kind=0)


def boundaries():
    for text in ("", "\0", "A\0B", "\0\0", "\ufeff", "aé界🗺", "界" * 126, "🗺" * 63,
                 "x" * 124 + "\U0010ffff", "\u007f\u0080\u07ff\u0800\uffff\U00010000"):
        data = descriptor(text.encode("utf-16-le"))
        want = text.encode()
        yield packet(data, want, room=len(want))
        yield packet(data, want, index=255)
        if want:
            yield packet(data, None, room=len(want) - 1)
        for cut in range(len(data)):
            yield packet(data[:cut], None)

    for length in range(1, 254, 2):
        bad = descriptor(bytes(length))
        yield packet(bad, None)
        yield packet(bad, None, index=0, kind=0)
    for data in (b"\x04\x01x\0", b"\x02\x03x\0", b"\x04\x03x\0y\0",
                 b"\x04\x03" + bytes(258), b"\x00\x03" + bytes(254)):
        yield packet(data, None)
        yield packet(data, None, index=0, kind=0)


def malformed():
    for unit in range(0xd800, 0xe000):
        yield packet(descriptor(pack("<HH", 65, unit)), None)
    for a, b in ((0xd800, 0), (0xd800, 0xdbff), (0xdbff, 0xe000), (0xdc00, 0xd800)):
        yield packet(descriptor(pack("<HH", a, b)), None)
    yield packet(descriptor(b"x\0" * 125 + b"\0\xd8"), None)


def scalars():
    for first, stop, step in ((0, 0xd800, 126), (0xe000, 0x10000, 126), (0x10000, 0x110000, 63)):
        for start in range(first, stop, step):
            text = "".join(map(chr, range(start, min(start + step, stop))))
            yield packet(descriptor(text.encode("utf-16-le")), text.encode())


def check(program, label, cases):
    rows = list(cases)
    result = subprocess.run([program], input=b"".join(rows), timeout=30)
    if result.returncode:
        raise SystemExit(f"{label}: USB string test exited {result.returncode}")
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", nargs="+")
    for program in parser.parse_args().program:
        total = check(program, "final zero", [packet(descriptor(b"x\0\0\0"), b"x\0")])
        total += check(program, "language IDs", languages())
        total += check(program, "descriptor bounds", boundaries())
        total += check(program, "surrogates", malformed())
        total += check(program, "Unicode scalars", scalars())
        print(f"{program} passed {total} USB string checks")
