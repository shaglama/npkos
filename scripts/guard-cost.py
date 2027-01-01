#!/usr/bin/env python3
"""Measure both spin guard paths after scripts/build.sh -O2 tests/kernel/lock_test.npk."""

import statistics
import sys

from cost import cost_lines

GUARDS = 1_000_000
SAMPLES = 11
LEVELS = (1000, 5010)

lines = cost_lines("lock_test", SAMPLES * len(LEVELS))
samples = {level: [] for level in LEVELS}
for level, line in zip(LEVELS * SAMPLES, lines, strict=True):
    fields = line.split(b" ")
    if (len(fields) != 3 or not all(field.isdigit() for field in fields)
            or int(fields[0]) != level or int(fields[1]) != GUARDS or not int(fields[2])):
        sys.exit(f"expected {GUARDS} guarded increments at level {level}, got {line!r}")
    samples[level].append(int(fields[2]))

failed = []
for level, ticks in samples.items():
    median = statistics.median(ticks)
    print(f"Level {level}, TSC ticks for {GUARDS:,} guarded increments")
    print(*ticks)
    print(f"Median {median / GUARDS:.3f} ticks per guard")
    if median >= 100 * GUARDS:
        failed.append(str(level))
if failed:
    sys.exit("median reached or exceeded 100 ticks per guard at " + ", ".join(failed))
