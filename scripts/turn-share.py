#!/usr/bin/env python3
"""Measure timer preemption after scripts/build.sh -O2 tests/kernel/preempt_test.npk."""

import sys

from cost import cost_lines

HZ = 3_200_000_000
WORKERS = 3

lines = cost_lines("preempt_test", WORKERS, cpu=f"host,tsc-frequency={HZ}", command="guarded share")
if not all(s.isdigit() for s in lines):
    sys.exit(f"unexpected worker measurements {lines!r}")
ticks = [int(s) for s in lines]
total = sum(ticks)
if total != 2 * HZ:
    sys.exit(f"expected two seconds at {HZ} Hz, got {total} ticks")

for number, n in enumerate(ticks, 1):
    print(f"Worker {number} received {n:,} TSC ticks ({n / total:.3%})")
if any(20 * abs(WORKERS * n - total) > total for n in ticks):
    sys.exit("a worker differed from one third by more than 5% of its fair share")
