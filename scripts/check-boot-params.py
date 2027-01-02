#!/usr/bin/env python3
"""Pack known E820 rows in direct and indirect chains, then damage half the chains."""

import argparse
from random import Random
from struct import pack, pack_into
import subprocess

TOP = 1 << 64


def row(r):
    return pack("<QQI", r.randrange(1 << 58), r.randrange(1, 1 << 38), r.choice([1, 2, 3, 4, 0xffffffff]))


def case(r, mode):
    page = bytearray(4096)
    pack_into("<HBB4sH", page, 0x1fe, 0xaa55, 0xeb, 0x6a, b"HdrS", 0x20f)
    page[0x1e8] = r.randrange(1, 129)
    want = b"".join(row(r) for _ in range(page[0x1e8]))
    page[0x2d0:0x2d0 + len(want)] = want
    base = r.choice([0x101001, 1 << 32, (1 << 60) + 3, TOP - 65536])
    pack_into("<Q", page, 0x250, base)
    count = r.randrange(1, 13)
    data, nodes, claims = bytearray(), [], 0
    for index in range(count):
        nodes.append(len(data))
        indirect = r.randrange(2)
        kind = r.choice([1, 1, 1, 77])
        blob = b"".join(row(r) for _ in range(r.randrange(1, 5)))
        if kind == 1:
            want += blob
        if indirect:
            data += pack("<QII", 0, 1 << 31, 24)
            data += pack("<IIQQ", (1 << 31) | kind, 0, len(blob), base + len(data) + 24)
        else:
            data += pack("<QII", 0, kind, len(blob))
        data += blob
        claims += 1 + indirect
        if index + 1 < count:
            pack_into("<Q", data, nodes[-1], base + len(data))
    if mode == 0:
        pack_into("<Q", data, nodes[-1], base + r.choice(nodes))
    elif mode == 1:
        pack_into("<I", data, r.choice(nodes) + 12, 0xffffffff)
    elif mode == 2:
        data = data[:r.randrange(1, len(data))]
    elif mode == 3:
        pack_into("<Q", data, nodes[-1], TOP - 1)
    elif mode == 4:
        pack_into("<QQ", page, 0x2d0, TOP - 7, 8)
    if mode < 5:
        want = b""
    return pack("<IIIQ", len(want) // 20, claims, len(data), base) + page + data + want


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", nargs="+")
    parser.add_argument("--batches", type=int, default=1)
    args = parser.parse_args()
    if args.batches < 1:
        parser.error("need at least one batch")
    rng = Random(1224)
    for batch in range(args.batches):
        packet = b"".join(case(rng, i % 10) for i in range(100))
        for program in args.program:
            status = subprocess.run([program], input=packet, timeout=30).returncode
            if status:
                raise SystemExit(f"chain batch {batch}: zero page test exited {status}")
    print(f"Checked {100 * args.batches} zero pages per program")
