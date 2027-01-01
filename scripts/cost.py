"""Run a cost kernel on the same one-processor KVM machine for each measurement."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def cost_lines(kernel, expected, *, cpu="host", command="cost"):
    run = subprocess.run([
        "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-display", "none",
        "-serial", "stdio", "-no-reboot", "-device", "isa-debug-exit,iobase=0x501,iosize=4",
        "-machine", "q35", "-accel", "kvm", "-cpu", cpu, "-smp", "1", "-m", "128M",
        "-kernel", f"build/O2/{kernel}.elf", "-append", command,
    ], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=30)
    lines = run.stdout.splitlines()
    if run.returncode != 1 or len(lines) != expected:
        sys.exit(f"unexpected QEMU exit {run.returncode} or output {run.stdout!r}")
    return lines
