#!/usr/bin/env python3
"""Exercise both host readers on the same seeded batches at -O0 and -O2."""

import argparse
from pathlib import Path
from random import Random
import runpy
import subprocess
from time import monotonic

scripts = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/make-scripts.py"))
elf = scripts["elf"]
segment = elf["segment"]
stack = elf["KINDS"]["GNU_STACK"]
prop = elf["KINDS"]["GNU_PROPERTY"]


def binary(r):
    # Place the table at an arbitrary byte of a known mapping. Mix
    # irrelevant fields, duplicate stack flags, properties and a path.
    address = r.randint(16, 1024) * 4096
    base = r.choice([0, 4096, 8192])
    at = base + r.randrange(64, 512)
    rows = [segment(at=address, offset=base, length=8192, flags=r.randrange(8))]
    for _ in range(r.randrange(1, 10)):
        tag = r.choice([0, 4, 7, 0xffffffff, stack, stack, prop])
        rows.append((tag, r.getrandbits(32), *(r.getrandbits(64) for _ in range(6))))
    r.shuffle(rows)
    n = r.choice([0, 1, 2, 4095, 4096, 4097, r.randrange(3, 1025)])
    path = r.randbytes(max(0, n - 1)) + (b"\0" if n else b"")
    pos = at + (len(rows) + 1) * 56
    rows.insert(r.randrange(len(rows) + 1), segment(3, offset=pos, length=n))
    kind = r.choice([2, 3])
    data = elf["image"](*rows, offset=at, kind=kind) + path
    if not 2 <= n <= 4096:
        return "size", data, elf["ENOEXEC"], b""
    case = r.randrange(8)
    if case == 0:
        return "terminator", data[:-1] + b"x", elf["ENOEXEC"], b""
    if case == 1:
        return "short", data[:-r.randint(1, n)], elf["EIO"], b""
    if case == 2:
        return "short table", data[:r.randrange(pos)], elf["ENOEXEC"], b""
    if path[0] == 0:
        return "empty", data, elf["EACCES"], b""
    execute = next((w[1] & 1 for w in reversed(rows) if w[0] == stack), 0)
    index = max((i for i, w in enumerate(rows, 1) if w[0] == prop), default=0)
    want = elf["expected"](rows, offset=at, phdr=address + at - base, execute=execute,
                           movable=kind == 3, prop=index, path_at=pos, length=n, name=path.split(b"\0")[0])
    return "fields", data, elf["OK"], want


def script(r):
    leading = r.choice([0, 1, r.randrange(256)])
    name = r.choice([r.randbytes(r.randrange(320)), b"x" * r.randrange(249, 260)])
    arg = r.choice([b"", b" ", b"\t \t"]) + r.randbytes(r.randrange(320))
    tail = r.choice([b"", b"\t  ", b" \nbody", b"\0z\n"])
    line = b"#!" + b"\t" * leading + name + arg + tail
    yield from scripts["cuts"](line)
    code, path, arg = scripts["oracle"](line)
    if code == scripts["SCRIPT"]:
        mode, answer = r.choice([("FOUND", "BINARY"), ("MISSING", "ENOENT"), ("DIRECTORY", "EACCES"),
                                 ("DENIED", "EACCES"), ("STALE", "ESTALE")])
        yield scripts["record"](line, scripts[answer], path, arg, scripts[mode], scripts["GOOD"])


def run(args):
    rng = Random(args.seed)
    start = monotonic()
    report = 60
    count = 0
    print(f"seed {args.seed}, {args.seconds}s, {args.directory}", flush=True)
    while monotonic() - start < args.seconds:
        images = elf["records"](binary(rng) for _ in range(32))
        lines = b"".join(case for _ in range(32) for case in script(rng))
        for test, data in [("elf_test", images), ("script_test", lines)]:
            for level in ("O0", "O2"):
                program = args.directory / f"{test}.{level}"
                try:
                    subprocess.run([program], input=data, timeout=30, check=True)
                except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                    path = Path(f"build/{program.name}-{args.seed}-{count}.bin")
                    path.write_bytes(data)
                    print(f"Replay with {program} < {path}", flush=True)
                    raise
        count += 32
        elapsed = monotonic() - start
        if elapsed >= report or elapsed >= args.seconds:
            print(f"{elapsed:.2f}s, {count} per reader at each level", flush=True)
            report += 60


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=522)
    parser.add_argument("--seconds", type=int, default=3600)
    parser.add_argument("--directory", type=Path, default=Path("build/host"))
    options = parser.parse_args()
    if options.seconds <= 0:
        parser.error("duration must be positive")
    run(options)
