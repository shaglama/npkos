#!/usr/bin/env python3
"""Pass native ELF files and complete or truncated headers to kernel_plan."""

import argparse
from pathlib import Path
from struct import pack, pack_into, unpack_from
import subprocess

PAGE = 4096
FIRST = 1 << 20
LINK = 0xffffffff80000000 + FIRST


def fixture():
    data = bytearray(4 * PAGE)
    pack_into("<16sHHIQQQIHHHHHH", data, 0, b"\x7fELF\2\1\1", 2, 62, 1, LINK + 32,
              64, 0, 0, 64, 56, 5, 0, 0, 0)
    pack_into("<II6Q", data, 64, 4, 4, PAGE, LINK, FIRST, 20, 20, 4)
    pack_into("<III4sI", data, PAGE, 4, 4, 18, b"Xen", FIRST + 32)
    for i, flags in enumerate((5, 5, 4, 6)):
        offset = i * PAGE
        pack_into("<II6Q", data, 120 + i * 56, 1, flags, PAGE + offset,
                  LINK + offset, FIRST + offset, 0 if i == 3 else PAGE, PAGE, PAGE)
    return data


def packet(data, size=0):
    return pack("<QQ", len(data), size) + data


def cases():
    data = fixture()
    yield packet(data, len(data))
    for stop in [*range(345), PAGE - 1, *range(PAGE, PAGE + 20), len(data) - 1]:
        yield packet(data[:stop])
    # The note and its descriptor have to agree with the boot load.
    for i in [0, 4, 5, 6, 16, 18, 20, 24, 32, 52, 54, 56, 64, 68, 72, 80, 88,
              96, 104, 112, 120, 176, 232, 288, *range(PAGE, PAGE + 20)]:
        changed = data.copy()
        changed[i] ^= 1
        yield packet(changed)
    for address in (LINK + 19, LINK + PAGE):
        changed = data.copy()
        pack_into("<Q", changed, 24, address)
        pack_into("<I", changed, PAGE + 16, FIRST + address - LINK)
        yield packet(changed)
    for offset in (32, 72, 128, 296, 320, 328):
        changed = data.copy()
        pack_into("<Q", changed, offset, (1 << 64) - 1)
        yield packet(changed)


def check(program, batch, label):
    result = subprocess.run([program], input=batch, timeout=30)
    if result.returncode:
        raise SystemExit(f"{label}: kernel image test exited {result.returncode}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--images", type=Path, nargs="+")
    args = parser.parse_args()
    if args.images:
        for path in args.images:
            data = path.read_bytes()
            last = unpack_from("<II6Q", data, 64 + 4 * 56)
            if last[0] != 1 or last[4] <= FIRST or last[6] == 0:
                raise SystemExit(f"{path}: missing final kernel load")
            check(args.program, packet(data, last[4] + last[6] - FIRST), path)
        print(f"Checked {len(args.images)} complete kernel files")
    else:
        batch = list(cases())
        check(args.program, b"".join(batch), "generated headers")
        print(f"Checked {len(batch)} kernel image cases")
