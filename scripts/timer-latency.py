#!/usr/bin/env python3
"""Check every one-shot expiry on an otherwise idle KVM host."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COUNT = 1000
LIMIT_NS = 100_000


def measure(mode, classic):
    words = "timer samples"
    if mode == "countdown":
        words += " countdown clearcpuid=tsc_deadline_timer"
    model = "host,-x2apic" if classic else "host"
    args = [
        "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-display", "none",
        "-serial", "stdio", "-no-reboot", "-device", "isa-debug-exit,iobase=0x501,iosize=4",
        "-machine", "q35", "-accel", "kvm", "-cpu", model, "-smp", "1", "-m", "128M",
        "-kernel", "build/O2/apic_test.elf", "-append", words,
    ]
    run = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=45, text=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=ROOT / "build", prefix="timer-",
                                     suffix=".log", delete=False) as log:
        log.write(run.stdout)
        print(f"{mode} samples in {Path(log.name).relative_to(ROOT)}")
    lines = run.stdout.splitlines()
    if run.returncode != 1 or len(lines) != COUNT + 8 or lines[:2] != [
        "ok verified timer mode", f"ok {mode}"
    ] or lines[2] not in ("ok xAPIC", "ok x2APIC") or lines[3:6] != [
        "ok overdue and rearm in handler", "ok cancel pending vector", "ok replace pending vector"
    ] or lines[-2:] != ["ok 1000 deadlines", "fine"]:
        sys.exit(f"{mode} mode or guest check failed\n{run.stderr}\n{lines[:6]}\n{lines[-2:]}")
    if classic and lines[2] != "ok xAPIC":
        sys.exit("x2APIC was still active")
    previous = 0
    seed = 324
    late = []
    extra = 0
    gaps = []
    for i, line in enumerate(lines[6:-2]):
        delay, goal, actual, vectors, last = map(int, line.split())
        seed = (seed * 6364136223846793005 + 1) % (1 << 64)
        if delay != 10000 + (seed >> 16) % 9990001 or goal < previous + delay:
            sys.exit(f"{mode} request {i} has an invalid interval")
        if vectors < 1 or actual < goal:
            sys.exit(f"{mode} request {i} missed or early")
        if last and not previous <= last <= actual:
            sys.exit(f"{mode} request {i} has an invalid poll timestamp")
        gaps.append(actual - last if last else None)
        extra += vectors - 1
        late.append(actual - goal)
        previous = actual
    misses = sum(value >= LIMIT_NS for value in late)
    print(f"{lines[2][3:]} {mode}  {COUNT} requests  {extra} additional interrupts  "
          f"maximum {max(late)} ns late  {misses} at or above {LIMIT_NS} ns")
    if misses:
        first = next(i for i, value in enumerate(late) if value >= LIMIT_NS)
        print(f"  seed 324 first miss {first} at {late[first]} ns, "
              f"gap from last guest poll {gaps[first]} ns")
    # One timestamp per expiry. An additional delivery would go unmeasured.
    return misses == 0 and extra == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--classic", action="store_true", help="exercise the xAPIC register page")
    options = parser.parse_args()
    results = [measure(mode, options.classic) for mode in ("countdown", "TSC deadline")]
    sys.exit(0 if all(results) else 1)
