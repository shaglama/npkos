#!/usr/bin/env python3
"""Measure timer preemption after scripts/build.sh -O2 tests/kernel/preempt_test.npk."""

import argparse
import sys

from cost import cost_lines

HZ = 3_200_000_000
WORKERS = 3

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--local", action="store_true", help="hand IRQ0 over to the local timer")
parser.add_argument("--countdown", action="store_true", help="force local countdown mode")
options = parser.parse_args()
words = "guarded share"
if options.local or options.countdown:
    words += " handoff pending"
if options.countdown:
    words += " clearcpuid=tsc_deadline_timer"
lines = cost_lines("preempt_test", WORKERS, cpu=f"host,tsc-frequency={HZ}", command=words)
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
