#!/usr/bin/env python3
"""Measure the -O2 heap_test kernel on KVM after scripts/build.sh -O2 tests/kernel/heap_test.npk."""

import statistics
import sys

from cost import cost_lines

PAIRS = 1_000_000
SAMPLES = 11

lines = cost_lines("heap_test", SAMPLES)
if not all(s.isdigit() and int(s) for s in lines):
    sys.exit(f"unexpected heap measurements {lines!r}")
ticks = [int(s) for s in lines]
median = statistics.median(ticks)
print(f"TSC ticks for {PAIRS:,} pairs of alloc(100) and dalloc")
print(*ticks)
print(f"Median {median / PAIRS:.3f} ticks per pair")
if median >= 150 * PAIRS:
    sys.exit("median reached or exceeded 150 ticks per pair")
