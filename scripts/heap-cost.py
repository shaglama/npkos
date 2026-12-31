#!/usr/bin/env python3
"""Measure the -O2 heap_test kernel on KVM after scripts/build.sh -O2 tests/kernel/heap_test.npk."""

import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAIRS = 1_000_000
SAMPLES = 11

run = subprocess.run([
    "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-display", "none",
    "-serial", "stdio", "-no-reboot", "-device", "isa-debug-exit,iobase=0x501,iosize=4",
    "-machine", "q35", "-accel", "kvm", "-cpu", "host", "-smp", "1", "-m", "128M",
    "-kernel", "build/O2/heap_test.elf", "-append", "cost",
], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=30)
lines = run.stdout.splitlines()
if run.returncode != 1 or len(lines) != SAMPLES or not all(s.isdigit() and int(s) for s in lines):
    sys.exit(f"unexpected QEMU exit {run.returncode} or output {run.stdout!r}")
ticks = [int(s) for s in lines]
median = statistics.median(ticks)
print(f"TSC ticks for {PAIRS:,} pairs of alloc(100) and dalloc")
print(*ticks)
print(f"Median {median / PAIRS:.3f} ticks per pair")
if median >= 150 * PAIRS:
    sys.exit("median reached or exceeded 150 ticks per pair")
