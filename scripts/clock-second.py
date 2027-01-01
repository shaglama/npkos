#!/usr/bin/env python3
"""Compare one guest second with host monotonic time at two serial markers."""

import argparse
import select
import subprocess
import sys
import time
from pathlib import Path


def marker(pipe, expected):
    if not select.select([pipe], [], [], 10)[0]:
        sys.exit(f"timeout waiting for {expected!r}")
    byte = pipe.read(1)
    now = time.monotonic_ns()
    if byte != expected:
        sys.exit(f"expected {expected!r}, got {byte!r}")
    return now


def measure(level, cpu, machine, words):
    args = [
        "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-display", "none",
        "-serial", "stdio", "-no-reboot", "-device", "isa-debug-exit,iobase=0x501,iosize=4",
        "-machine", machine, "-accel", "kvm" if cpu == "host" else "tcg,thread=multi",
        "-cpu", cpu, "-smp", "1", "-m", "128M", "-kernel", f"build/{level}/clock_test.elf",
        "-append", "guest running second" + words,
    ]
    with subprocess.Popen(args, cwd=Path(__file__).resolve().parent.parent,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, bufsize=0) as guest:
        try:
            start = marker(guest.stdout, b"A")
            stop = marker(guest.stdout, b"B")
            if guest.wait(timeout=5) != 1 or guest.stdout.read():
                sys.exit("unexpected guest exit or trailing output")
        finally:
            if guest.poll() is None:
                guest.kill()
    return stop - start


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kvm", action="store_true", help="also check KVM and its PIT fallback")
    options = parser.parse_args()
    machines = [("max", "q35", " pit"), ("qemu64", "q35", " pit")]
    if options.kvm:
        machines += [("host", "q35,pit=off", " kvm"), ("host", "q35", " pit clearcpuid=kvmclock")]
    failed = False
    for model, board, extra in machines:
        for build in ("O0", "O2"):
            ns = measure(build, model, board, extra)
            error = ns - 1_000_000_000
            print(f"{model} {board}{extra} {build}: {ns} ns ({error:+d} ns)", flush=True)
            failed |= abs(error) > 1_000_000
    if failed:
        sys.exit("a guest second differed from host monotonic time by more than 0.1%")
