#!/usr/bin/env python3
"""Replay raw firmware ranges against the ordinary Nitpick memory map resolver."""

import argparse
from pathlib import Path
from random import Random
import struct
import subprocess
import tomllib

from firmware_map import MAX_ROWS, TOP, decode

FIXTURES = Path(__file__).resolve().parents[1] / "tests/data/memmap"
PAGE = 4096


def model(entries):
    # Use Python's unbounded endpoints. At each gap between cuts, inspect
    # every covering input instead of maintaining the resolver's counters.
    cuts = sorted({v for first, last, _ in entries for v in (first, last + 1)})
    regions = []
    for lo, hi in zip(cuts, cuts[1:]):
        kinds = {k for first, last, k in entries if first <= lo <= last}
        if not kinds:
            continue
        other = kinds - {1}
        kind = 1
        if other:
            kind = other.pop() if len(other) == 1 else 2
        claimed = int(bool(kinds & {1, 3, 4}))
        if regions and regions[-1][1:] == (lo, kind, claimed):
            lo = regions.pop()[0]
        regions.append((lo, hi, kind, claimed))

    ram = 0
    runs = []
    for start, end, kind, _ in regions:
        if end - start > TOP:
            raise ValueError("merged region exceeds 64 bits")
        if kind == 1:
            ram += end - start
            first = (start + PAGE - 1) // PAGE * PAGE
            stop = end // PAGE * PAGE
            if first < stop:
                runs.append((first, stop - first))
    if ram > TOP:
        raise ValueError("total RAM exceeds 64 bits")
    runs.sort(key=lambda pair: (-pair[1], pair[0]))
    kept, lost = runs[:512], runs[512:]
    free = sum(size for _, size in kept)
    omitted = sum(size for _, size in lost)
    totals = (ram, ram - free - omitted, free, omitted, len(lost))
    return totals, [(a, b - a, k, c) for a, b, k, c in regions], sorted(kept)


def words(*values):
    return struct.pack(f"<{len(values)}Q", *values)


def packet(entries):
    totals, regions, runs = model(entries)
    header = words(len(entries), len(regions), len(runs), *totals)
    return header + b"".join(words(*r) for table in (entries, regions, runs) for r in table)


def generated(count):
    # Only the last byte of this reservation overlaps the second page.
    yield "inclusive end", [(0, 3 * PAGE - 1, 1), (1, PAGE, 2)]
    yield "joined page", [(1, PAGE - 1, 1), (0, 0, 1)]
    yield "last page", [(TOP - PAGE + 1, TOP, 1)]
    yield "last byte", [(TOP - PAGE + 1, TOP, 1), (TOP, TOP, 2)]
    yield "mixed claims", [(0, 63, 2), (2, 4, 1), (5, 24, 3), (19, 79, 4)]
    yield "largest run last", [(i * 3 * PAGE, (3 * i + 1 + (i == MAX_ROWS - 1)) * PAGE - 1, 1)
                               for i in range(MAX_ROWS)]
    rng = Random(1260)
    for i in range(count):
        base = rng.choice([0, 1 << 32, TOP + 1 - 64 * PAGE])
        end = base + 64 * PAGE - 1
        entries = [(base, end, 1)]
        for _ in range(rng.randrange(1, 33)):
            start = rng.randint(base, end)
            entries.append((start, rng.randint(start, end), rng.randint(1, 4)))
        rng.shuffle(entries)
        yield f"overlap {i}", entries


def cases(paths, count):
    for name, rows in generated(count):
        yield name, packet(rows), 0
    # A literal page keeps the model and the test adapter independently
    # accountable for the wire format, especially the claimed bit and totals.
    page = (1, 1, 1, PAGE, 0, PAGE, 0, 0, 0, PAGE - 1, 1, 0, PAGE, 1, 1, 0, PAGE)
    if packet([(0, PAGE - 1, 1)]) != words(*page):
        raise SystemExit("wrong model for one free page")
    for index, label, status in [(5, "free bytes", 14), (13, "kind", 13),
                                 (14, "claim", 13), (15, "run", 11)]:
        broken = list(page)
        broken[index] ^= 1
        yield f"damaged {label}", words(*broken), status
    # Exercise the host adapter's own checks even if capture refused the input.
    for first, last in [(2, 1), (0, TOP)]:
        yield "bad endpoints", words(1, 0, 0, 0, 0, 0, 0, 0, first, last, 1), 2
    yield "short row", words(1, 0, 0, 0, 0, 0, 0, 0, 1, 2), 1
    yield "large count", words(TOP, 0, 0, 0, 0, 0, 0, 0), 1
    yield "trailing byte", words(*page) + b"\0", 1
    # Require the control even if an accidental rename empties the directory.
    control = FIXTURES / "kvm.toml"
    for path in [control, *sorted(set(FIXTURES.glob("*.toml")) - {control}), *paths]:
        try:
            with path.open("rb") as file:
                raw = file.read(1024 * 1024)
            if len(raw) == 1024 * 1024:
                raise ValueError("capture must be smaller than 1 MiB")
            doc = tomllib.loads(raw.decode("utf-8"))
            rows = decode(doc)
            if path == control and doc["environment"] != "virtual":
                raise ValueError("the KVM control must be marked virtual")
            data = packet(rows)
            yield path.name, data, 0
            yield f"{path.name} reversed", packet(rows[::-1]), 0
            if path in paths:
                _, regions, runs, ram, _, free, _, _ = struct.unpack_from("<8Q", data)
                print(f"{path} ({doc['environment']})  {len(rows)} rows  {regions} regions  "
                      f"{runs} runs  {ram} RAM bytes  {free} free before reservations")
        except (OSError, ValueError, RecursionError) as error:
            raise SystemExit(f"{path}: {error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path, nargs="+")
    parser.add_argument("--capture", type=Path, action="append", default=[])
    parser.add_argument("--overlaps", type=int, default=32)
    args = parser.parse_args()
    if args.overlaps < 0:
        parser.error("--overlaps must be nonnegative")
    for program in args.program:
        total = 0
        for label, data, expected in cases(args.capture, args.overlaps):
            status = subprocess.run([program], input=data, timeout=10).returncode
            if status != expected:
                raise SystemExit(f"{label}: firmware map test exited {status}, expected {expected}")
            total += 1
        print(f"{program} passed {total} firmware map checks")


if __name__ == "__main__":
    main()
