#!/usr/bin/env python3
"""Check kernel placement against a byte map and the PT_LOADs of real builds."""

import argparse
from pathlib import Path
from random import Random
from struct import pack, unpack_from
import subprocess

PAGE = 4096
FIRST = 1 << 20
LIMIT = 1 << 30
KBASE = 0xffffffff80000000


def packet(headers, source, cap, rows, live, want):
    size = max(p + n for _, _, _, _, p, _, n, _ in headers) - FIRST
    length = (size + PAGE - 1) // PAGE * PAGE
    data = pack("<6Q", *source, cap, want, size, length)
    data += b"".join(pack("<II6Q", *s) for s in headers)
    data += b"".join(pack("<QQI", *row) for row in rows)
    data += b"".join(pack("<QQ", *span) for span in live)
    assert len(data) == 424
    return data


def generated(r):
    headers = []
    at = FIRST
    for flags in (5, 5, 4, 6):
        n = r.randrange(1, 2 * PAGE + 1)
        length = n if flags != 6 else r.choice((0, r.randrange(n + 1)))
        headers.append((1, flags, PAGE + at - FIRST, KBASE + at, at, length, n, PAGE))
        at += (n + PAGE - 1) // PAGE * PAGE
    size = at - FIRST
    width = 32 * PAGE
    low = r.choice((FIRST - PAGE, FIRST, FIRST, LIMIT - width // 2))
    cap = r.choice((low + r.randrange(width), LIMIT, 1 << 44))
    source = (r.choice((low + r.randrange(width), 32 * FIRST)), PAGE + size)
    rows = [(low, width, 1)] if r.randrange(2) else []
    while len(rows) < 6:
        rows.append((low + r.randrange(width), r.randrange(1, width // 3),
                     r.choice((1, 1, 1, 2, 3, 4, 0xffffffff))))
    live = [(low + r.randrange(width), r.randrange(1, 2 * PAGE)) for _ in range(2)]

    # Mark each byte directly. Include space for rows ending beyond the
    # nominal window. Unknown memory, even one byte, breaks a candidate.
    free = bytearray(2 * width)
    for p, n, kind in rows:
        if kind == 1:
            free[p - low:p - low + n] = b"\1" * n
    blocked = [(p, n) for p, n, kind in rows if kind != 1]
    for p, n in [source, *live, *blocked]:
        left = max(p - low, 0)
        right = min(p + n - low, len(free))
        if left < right:
            free[left:right] = bytes(right - left)
    want = 0
    stop = min(cap, LIMIT)
    if source[0] + source[1] <= stop:
        last = min(stop, low + len(free)) - size
        for p in range(max(FIRST, low), last + 1, PAGE):
            if free.find(b"\0", p - low, p - low + size) == -1:
                want = p
                break
    return packet(headers, source, cap, rows, live, want)


def boundaries():
    # Three full pages and one byte of BSS. Move one claim at a time
    # into the padding of the last page, then leave exactly one fit.
    headers = []
    for i, flags in enumerate((5, 5, 4, 6)):
        p = FIRST + i * PAGE
        n = PAGE if i < 3 else 0
        headers.append((1, flags, (i + 1) * PAGE, KBASE + p, p, n, n or 1, PAGE))
    width = 4 * PAGE
    after = FIRST + width
    source = (after + width, width)
    rows = [(FIRST, 2 * width, 1)] + [(0, 0, 0)] * 5
    live = [(0, 0), (0, 0)]
    for index in (0, 1):
        claims = live.copy()
        claims[index] = (after - 1, 1)
        yield packet(headers, source, LIMIT, rows, claims, after)
    for kind in (2, 3, 4, 0xffffffff):
        firmware = rows.copy()
        firmware[1] = (after - 1, 1, kind)
        yield packet(headers, source, LIMIT, firmware, live, after)
    # Two disjoint runs cannot accommodate an image across their gap.
    hole = [(FIRST, width - 1, 1), (after, width - 1, 1)] + [(0, 0, 0)] * 4
    yield packet(headers, source, LIMIT, hole, live, 0)
    # A source touching either end of the destination is allowed.
    yield packet(headers, (after, width), LIMIT, rows, live, FIRST)
    yield packet(headers, (FIRST, width), LIMIT, rows, live, after)
    yield packet(headers, (FIRST + 1, width), LIMIT, rows, live, 0)


def linked(path):
    data = path.read_bytes()
    table, = unpack_from("<Q", data, 32)
    stride, count = unpack_from("<HH", data, 54)
    headers = [unpack_from("<II6Q", data, table + i * stride) for i in range(count)]
    loads = [s for s in headers if s[0] == 1]
    if len(loads) != 4:
        raise SystemExit(f"{path}: expected four load segments")
    source = (512 * FIRST, len(data))
    end = max(s[3] + s[6] for s in loads) - (KBASE + FIRST)
    need = (end + PAGE - 1) // PAGE * PAGE
    for base in (FIRST, 9 * FIRST + PAGE):
        for missing in (0, 1):
            rows = [(base, need - missing, 1)] + [(0, 0, 0)] * 5
            yield packet(loads, source, LIMIT, rows, [(0, 0)] * 2, 0 if missing else base)


def check(program, batch, label):
    result = subprocess.run([program], input=batch, timeout=30)
    if result.returncode:
        raise SystemExit(f"{label}: placement test exited {result.returncode}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program")
    parser.add_argument("--batches", type=int, default=1)
    parser.add_argument("--images", type=Path, nargs="+")
    args = parser.parse_args()
    if args.images:
        for path in args.images:
            check(args.program, b"".join(linked(path)), path)
        print(f"Checked two placements and short runs for {len(args.images)} linked kernels")
    else:
        if args.batches < 1:
            parser.error("need at least one batch")
        check(args.program, b"".join(boundaries()), "page boundaries")
        rng = Random(1225)
        for i in range(args.batches):
            check(args.program, b"".join(generated(rng) for _ in range(256)), f"map batch {i}")
        print(f"Checked {256 * args.batches} generated placement maps")
