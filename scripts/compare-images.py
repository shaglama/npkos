#!/usr/bin/env python3
"""Compare what two kernel images put into memory: scripts/compare-images.py A.elf B.elf

Two toolchains may order symbols and headers differently. The entry point and every loaded
segment, with its addresses, sizes, permissions and bytes, must be the same.
"""

import struct
import sys
from pathlib import Path

from symbols import Image

PT_LOAD = 1


def loaded(path):
    if not Path(path).is_file():
        sys.exit(f"{path} is missing")
    data = Path(path).read_bytes()
    if data[:6] != b"\x7fELF\x02\x01":
        sys.exit(f"{path}: not a 64-bit little-endian ELF file")
    entry, table = struct.unpack_from("<QQ", data, 24)
    size, count = struct.unpack_from("<HH", data, 54)
    segments = []
    for i in range(count):
        kind, flags, offset, virtual, physical, in_file, in_memory, _align = struct.unpack_from(
            "<IIQQQQQQ", data, table + i * size
        )
        if kind == PT_LOAD:
            place = f"{virtual:#x} at {physical:#x}, {in_file} of {in_memory} bytes, flags {flags}"
            segments.append((place, data[offset : offset + in_file]))
    return entry, segments


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    (entry_a, a), (entry_b, b) = loaded(sys.argv[1]), loaded(sys.argv[2])
    # The reference linker must define the same image bounds over p_memsz too.
    for path in sys.argv[1:]:
        Image(path)
    if entry_a != entry_b:
        sys.exit(f"entry points differ: {entry_a:#x} and {entry_b:#x}")
    if [place for place, _ in a] != [place for place, _ in b]:
        lines = [f"  {place}" for place, _ in a] + ["and"] + [f"  {place}" for place, _ in b]
        sys.exit("\n".join(["segments differ:"] + lines))
    for (place, x), (_, y) in zip(a, b):
        if x != y:
            at = next(i for i, (p, q) in enumerate(zip(x, y)) if p != q)
            sys.exit(f"segment {place} differs at byte {at:#x}: {x[at]:#x} and {y[at]:#x}")
    total = sum(len(x) for _, x in a)
    print(f"{len(a)} segments with {total} bytes are the same in both images")


main()
