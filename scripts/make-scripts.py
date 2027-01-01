#!/usr/bin/env python3
"""Compare interpreter requests to byte strings. Never run a supplied file."""

import argparse
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys

elf = runpy.run_path(str(Path(__file__).with_name("make-elf.py")))
BINARY, SCRIPT, ENOEXEC, EIO, EINVAL, EACCES, ENOENT, ELIBBAD, ELOOP, ESTALE, FAULT = range(11)
NONE, FOUND, MISSING, DIRECTORY, DENIED, STALE, SIX, FIVE = range(8)
GOOD = elf["header"](1, kind=3)


def oracle(b):
    if not b.startswith(b"#!"):
        return ENOEXEC, b"", b""
    # Look for a complete word before deciding how much argument fits.
    line = re.split(br"[\0\n]", b[2:], maxsplit=1)[0]
    parts = re.match(br"[ \t]*([^ \t]+)(?:[ \t]+(.*))?$", line)
    if not parts:
        code = ENOEXEC if len(line) >= 253 or b[2 + len(line):].startswith(b"\n") else EACCES
        return code, b"", b""
    if parts.end(1) > 253:
        return ENOEXEC, b"", b""
    arg = (parts[2] or b"")[:max(0, 253 - parts.start(2))]
    if len(line) >= 253 or b[2 + len(line):].startswith(b"\n"):
        arg = arg.rstrip(b" \t")
    return SCRIPT, parts[1], arg


def record(data, code, name=b"", arg=b"", mode=NONE, file=b""):
    fields = name, arg, file, data
    return struct.pack("<BB4H", mode, code, *map(len, fields)) + b"".join(fields)


def cuts(data):
    for i in range(min(len(data), 1000) + 1):
        yield record(data[:i], *oracle(data[:i]))


def dynamic(path, fault=False):
    load = elf["segment"](at=0 if fault else elf["BASE"])
    return elf["image"](load, elf["segment"](3, 176, length=len(path))) + path


def fixtures():
    yield from (b"", b"#", b"plain", b"#!", b"#!  \t", b"#!\t/n\t a b \tc\t \nbody",
                b"#!/a\r\n", b"#!\xff \x80\0junk\n", b"#!\t \0foo", b"#!/x\0 arg\n",
                b"#!/n " + b"a" * 1200, b"#!\t" + b"x" * 256 + b" ignored\n",
                b"#!/x\n", b"#!/y\n", b"bad", b"#! \t \n", b"#!/x arg \0\n",
                b"#!".ljust(254) + b"x ", b"#!".ljust(255) + b"x ",
                b"#!/x\n" + GOOD)
    for n in range(254, 258):
        for prefix, fill in [(b"#!", b"x"), (b"#!", b" "), (b"#!/n arg", b"\t")]:
            for tail in [b"", b"\0", b"\n", b" more", b"\tx"]:
                yield prefix.ljust(n, fill) + tail


def providers():
    name = b"/x"
    main = dynamic(name + b"\0")
    script = b"#!/x\n"
    for data in (main, script):
        for mode, code in [(MISSING, ENOENT), (DIRECTORY, EACCES), (DENIED, EACCES), (STALE, ESTALE)]:
            yield record(data, code, name, mode=mode)
        yield record(data, BINARY, name, mode=FOUND, file=GOOD)
    yield record(script, SCRIPT, name, mode=FOUND, file=b"#!/y\n")
    yield record(script, ELOOP, name, mode=SIX, file=script)
    yield record(script, BINARY, name, mode=FIVE, file=script + GOOD)
    yield record(script, ENOEXEC, name, mode=FOUND, file=b"bad")
    static = elf["image"](elf["segment"]())
    bad = dynamic(name + b"\0", fault=True)
    for data in (main, bad, static):
        table = 120 if data == static else 176
        for i in range(len(data)):
            yield record(data[:i], ENOEXEC if i < table else EIO)
    yield record(static, BINARY)
    yield record(bad, ENOENT, name, mode=MISSING)
    yield record(bad, FAULT, name, mode=FOUND, file=GOOD)
    for file in (script.ljust(64), elf["header"](1, machine=3), GOOD):
        for n in range(65):
            code = EIO if n < 64 else BINARY if file == GOOD else ELIBBAD
            yield record(main, code, name, mode=FOUND, file=file[:n])
    for n in (1, 2, 4095, 4096, 4097):
        path = b"x" * (n - 1) + b"\0"
        data = dynamic(path)
        for i in [*range(min(len(data), 1000)), len(data)]:
            if i < 176 or n not in range(2, 4097):
                yield record(data[:i], ENOEXEC)
            elif i < len(data):
                yield record(data[:i], EIO)
            else:
                yield record(data, BINARY, path[:-1], mode=FOUND, file=GOOD)


def check(program, cases):
    status = subprocess.run([program], input=b"".join(cases), timeout=30).returncode
    if status == 0:
        return
    if len(cases) == 1:
        sys.exit(f"{program}: exit {status}, expected {cases[0][1]}, record {cases[0][:300]!r}")
    middle = len(cases) // 2
    check(program, cases[:middle])
    check(program, cases[middle:])
    sys.exit(f"{program}: failed only as a batch, exit {status}")


def system():
    for path in sorted(Path("/usr/bin").iterdir()):
        if path.is_file():
            with path.open("rb") as f:
                data = f.read(1000)
            if data.startswith(b"#!"):
                yield data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system", action="store_true", help="include scripts from /usr/bin")
    parser.add_argument("program", nargs="+")
    args = parser.parse_args()
    files = list(fixtures())
    extra = list(system()) if args.system else []
    if args.system and not extra:
        sys.exit("no scripts in /usr/bin")
    cases = list(providers())
    for file in files + extra:
        cases.extend(cuts(file))
        code, path, arg = oracle(file)
        if code == SCRIPT:
            cases.append(record(file, BINARY, path, arg, FOUND, GOOD))
        else:
            cases.append(record(file, code))
        if len(cases) > 8192:
            for program in args.program:
                check(program, cases)
            cases.clear()
    for program in args.program:
        if cases:
            check(program, cases)
        print(f"{program} passed file lookups, {len(files)} fixtures and {len(extra)} system scripts with cuts")
