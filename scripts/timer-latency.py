#!/usr/bin/env python3
"""Check every one-shot expiry on an otherwise idle KVM host."""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COUNT = 1000
LIMIT_NS = 100_000


def place_vcpu(guest, control, cpu):
    with control.makefile() as replies:
        def request(name):
            control.sendall((json.dumps({"execute": name}) + "\n").encode())
            for line in replies:
                message = json.loads(line)
                if "return" in message:
                    return message["return"]
                if "error" in message:
                    raise RuntimeError(message["error"])
            raise RuntimeError("QEMU closed its monitor")

        if "QMP" not in json.loads(replies.readline()):
            raise RuntimeError("missing QEMU monitor greeting")
        request("qmp_capabilities")
        vcpu, = request("query-cpus-fast")
        tid = vcpu["thread-id"]
        tasks = Path(f"/proc/{guest.pid}/task")
        if not (tasks / str(tid)).is_dir():
            raise RuntimeError("vCPU does not belong to this guest")
        os.sched_setaffinity(tid, {cpu})
        if os.sched_getaffinity(tid) != {cpu}:
            raise RuntimeError("failed to place the vCPU")
        request("cont")


def pinned(args, cpu):
    """Start the guest stopped and pin its one vCPU before boot."""
    allowed = os.sched_getaffinity(0)
    if len(allowed) < 2 or cpu not in allowed:
        sys.exit("--vcpu needs an available CPU and a separate CPU for QEMU")
    control, monitor = socket.socketpair()
    with control, monitor:
        control.settimeout(5)
        fd = monitor.fileno()
        command = [*args, "-S", "-chardev", f"socket,id=qmp,fd={fd}",
                   "-mon", "chardev=qmp,mode=control"]
        # Start QEMU and its I/O threads on the remaining CPUs.
        # Restore our own mask immediately after spawning the guest.
        try:
            os.sched_setaffinity(0, allowed - {cpu})
            child = subprocess.Popen(command, cwd=ROOT, pass_fds=(fd,), text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        finally:
            os.sched_setaffinity(0, allowed)
        with child as guest:
            monitor.close()
            try:
                place_vcpu(guest, control, cpu)
                stdout, stderr = guest.communicate(timeout=45)
                return subprocess.CompletedProcess(command, guest.returncode, stdout, stderr)
            finally:
                if guest.poll() is None:
                    guest.kill()


def measure(mode, classic, cpu):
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
    if cpu is None:
        run = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=45, text=True)
    else:
        run = pinned(args, cpu)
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
    parser.add_argument("--vcpu", type=int, help="pin only the KVM vCPU to this Linux CPU number")
    options = parser.parse_args()
    results = [measure(mode, options.classic, options.vcpu) for mode in ("countdown", "TSC deadline")]
    sys.exit(0 if all(results) else 1)
