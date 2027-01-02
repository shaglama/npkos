#!/usr/bin/env python3
"""Compare the Nitpick EFI decoder and free runs with a byte-interval model."""

import argparse
from pathlib import Path
from random import Random
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/data/efi"
HEADER = struct.Struct("<8Q")  # research/efi.py
ROW = struct.Struct("<I4xQQQQ")
PAGE = 4096
TOP = (1 << 64) - 1
WB = 8
NV = 1 << 15
RUNTIME = 1 << 63


def descriptor(kind, start, pages=1, attr=WB, virtual=0):
    return ROW.pack(kind, start, virtual, pages, attr)


def padded(rows, stride):
    # Poison both the ABI alignment gap and the firmware's extension.
    return b"".join((row[:4] + b"\x5a" * 4 + row[8:]).ljust(stride, b"\xa5") for row in rows)


def expected(raw, stride):
    # Types in EFI order, including 9 and 10 (ACPI reclaimable and NVS).
    kinds = [2, 1, 1, 1, 1, 2, 2, 1, 2, 3, 4, 2, 2, 2, 2, 2]
    for offset in range(0, len(raw), stride):
        tag, start, _, pages, attr = ROW.unpack_from(raw, offset)
        kind = kinds[tag] if tag < len(kinds) else 2
        if kind == 1 and (not attr & WB or attr & RUNTIME or attr & NV):
            kind = 2
        yield start, pages * PAGE, kind, attr


def free_runs(rows, held):
    # All test inputs here are page-aligned. Use unbounded arithmetic,
    # and test coverage of each interval independently of the kernel sweep.
    claims = [(p, p + n, kind) for p, n, kind, _ in rows]
    if held:
        claims.append((held, held + PAGE, 2))
    ends = sorted({v for p, end, _ in claims for v in (p, end)})
    result = []
    for lo, hi in zip(ends, ends[1:]):
        if {kind for p, end, kind in claims if p <= lo < end} != {1}:
            continue
        if result and result[-1][1] == lo:
            lo = result.pop()[0]
        result.append((lo, hi))
    largest = sorted(result, key=lambda r: r[0] - r[1])[:512]
    return sorted((p, end - p) for p, end in largest)


def case(label, raw, stride, *, valid=True, capacity=2048, version=1, held=0, forbidden=0):
    rows = list(expected(raw, stride)) if valid else []
    runs = free_runs(rows, held) if valid else []
    header = struct.pack("<8Q", len(raw), stride, version, capacity, len(rows), len(runs),
                         held, forbidden)
    return label, (header + raw + b"".join(struct.pack("<4Q", *r) for r in rows)
                   + b"".join(struct.pack("<2Q", *r) for r in runs))


def captures(paths):
    for path in paths:
        data = path.read_bytes()
        if path.suffix == ".hex":
            data = bytes.fromhex(data.decode("ascii"))
        _, _, _, _, held, size, stride, version = HEADER.unpack_from(data)
        raw = data[HEADER.size:]
        if not raw or size != len(raw) or stride < ROW.size or size % stride or version != 1:
            raise ValueError(f"invalid EFI capture {path}")
        yield case(path.name, raw, stride, held=held)
        rows = [raw[i:i + ROW.size] for i in range(0, size, stride)]
        for width in (40, 48, 64):
            yield case(f"{path.name} at {width}", padded(rows, width), width, held=held)


def overlaps(count):
    # Start with three RAM runs, one ending exactly at 2^64. Vary the
    # overlaps, order, stride and live loader page independently.
    r = Random(1222)
    bases = [0, 1 << 32, (1 << 64) - PAGE * 64]
    for number in range(count):
        stride = r.choice([40, 41, 44, 48, 56, 61, 64, 72, 96, 128])
        rows = [descriptor(7, p, 64) for p in bases]
        for _ in range(r.randrange(1, 40)):
            start = r.randrange(64)
            p = r.choice(bases) + PAGE * start
            kind = r.choice([*range(17), 7, 7, 7, 0xfffffff0])
            attr = r.choice([WB, WB, 15, NV | WB, 0x40008, 0x100008, 0, 1, RUNTIME | WB])
            rows.append(descriptor(kind, p, r.randrange(1, 65 - start), attr))
        r.shuffle(rows)
        held = r.choice(bases) + PAGE * r.randrange(1, 64)
        yield case(f"overlap {number}", padded(rows, stride), stride,
                   held=held, capacity=len(rows) + 1)


def cases():
    ram = descriptor(7, 0x1000, 4)
    runtime = descriptor(7, 0x2000, attr=WB | RUNTIME)
    for size in (48, 40, 64):
        yield case(f"runtime exclusion at stride {size}", padded([ram, runtime], size),
                   size, capacity=2, forbidden=0x2000)
        yield case(f"reversed at {size}", padded([runtime, ram], size), size)
        yield case(f"last page at {size}", padded([ram, descriptor(7, TOP - 4095)], size), size)
    tags = [*range(17), 0x70000000, 0x80000000, 0xffffffff]
    rows = [descriptor(k, i * PAGE) for i, k in enumerate(tags)]
    yield case("every type", padded(rows, 48), 48)
    for attr in (0, 1, WB | NV, WB | RUNTIME, WB | (1 << 18), WB | (1 << 20)):
        rows = [descriptor(k, (k + 1) * PAGE, attr=attr) for k in tags[:16]]
        yield case(f"attributes {attr:#x}", padded(rows, 64), 64)
    yield case("live loader page", descriptor(2, 0x100000000, 3), 40, held=0x100001000)
    yield case("wide virtual address", descriptor(5, 0, virtual=TOP - 4095), 40)
    yield case("maximum length", descriptor(7, PAGE, TOP // PAGE), 40)
    yield case("unaligned copy", padded([ram, runtime], 43), 43)
    yield case("fragmented", b"".join(descriptor(7, i * 8192) for i in range(513)), 40)
    yield case("full input budget", ram * 2048, 40)
    yield case("over budget", ram * 2049, 40, valid=False, capacity=2049)
    yield case("no output", ram, 40, valid=False, capacity=0)
    yield case("no room", ram + runtime, 40, valid=False, capacity=1)
    for version in (0, 2, 0xffffffff):
        yield case("version", ram, 40, valid=False, version=version)
    for size in (0, 1, 20, 39, 41, 1 << 63, TOP):
        yield case("stride", ram, size, valid=False)
    for n in range(96):
        if n != 48:  # A full prefix is itself a valid map.
            yield case(f"cut at {n}", padded([ram, runtime], 48)[:n], 48, valid=False)
    for label, row in [
        ("zero pages", descriptor(0, 0, 0)),
        ("physical alignment", descriptor(7, 1)),
        ("virtual alignment", descriptor(5, 0, virtual=1)),
        ("physical end", descriptor(11, TOP - 4095, 2)),
        ("virtual end", descriptor(6, 0, 2, virtual=TOP - 4095)),
        ("byte count", descriptor(7, 0, 1 << 52)),
        ("huge count", descriptor(7, 0, TOP)),
    ]:
        yield case(label, ram + row, 40, valid=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path, nargs="+")
    parser.add_argument("--capture", type=Path, action="append", default=[])
    parser.add_argument("--overlaps", type=int, default=32, help="number of seeded overlap cases")
    args = parser.parse_args()
    files = [FIXTURES / f"{name}.hex" for name in ("unchanged", "changed")]
    tests = [*cases(), *captures(files + args.capture), *overlaps(args.overlaps)]
    for program in args.program:
        for label, data in tests:
            status = subprocess.run([program], input=data, timeout=10).returncode
            if status:
                raise SystemExit(f"{label}: EFI test exited {status}")
        print(f"{program} passed {len(tests)} EFI maps")


if __name__ == "__main__":
    main()
