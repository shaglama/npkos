#!/usr/bin/env python3
"""Check staged ELF reads against fixtures and optionally the host's readelf -lW."""

import argparse
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

HEADER = struct.Struct("<16sHHIQQQIHHHHHH")
ROW = struct.Struct("<IIQQQQQQ")
MAGIC = b"\x7fELF\2\1\1"
BASE = 0x400000
TOP = 0x7FFFFFFFF000
MAX = (1 << 64) - 1
OK, FAULT, ENOEXEC, EIO, EINVAL, EACCES = range(6)
KINDS = dict(NULL=0, LOAD=1, DYNAMIC=2, INTERP=3, NOTE=4, SHLIB=5, PHDR=6, TLS=7,
             GNU_EH_FRAME=0x6474E550, GNU_STACK=0x6474E551, GNU_RELRO=0x6474E552,
             GNU_PROPERTY=0x6474E553, GNU_SFRAME=0x6474E554)


def header(count, *, offset=64, kind=2, machine=62, stride=56, ident=MAGIC, size=64, version=1):
    return HEADER.pack(ident, kind, machine, version, BASE, offset, 0, 0,
                       size, stride, count, 0, 0, 0)


def segment(tag=1, offset=0, at=BASE, length=4096, size=None, flags=5, align=4096):
    return (tag, flags, offset, at, 0, length, length if size is None else size, align)


def image(*rows, offset=64, **options):
    return header(len(rows), offset=offset, **options).ljust(offset, b"\0") + b"".join(
        ROW.pack(*r) for r in rows)


def expected(rows, *, movable=False, entry=BASE, offset=64, phdr=BASE + 64,
             execute=False, prop=0, path_at=0, length=0, name=b""):
    prefix = struct.pack("<9Q", movable, entry, offset, len(rows), phdr,
                         execute, prop, path_at, length)
    return prefix + b"".join(struct.pack("<8Q", *r) for r in rows) + name


def fixtures():
    load = segment()
    for label, data in [
        ("empty", b""), ("text", b"plain text"), ("magic", image(load, ident=b"other")),
        ("machine", image(load, machine=3)), ("type", image(load, kind=1)),
        ("stride", image(load, stride=55)), ("empty table", header(0)),
        ("over 64 KiB", image(*([load] * 1171))), ("one byte short", image(load)[:-1]),
        ("table wraps", header(1, offset=MAX - 55)), ("unreadable table", header(1, offset=1 << 63)),
    ]:
        yield label, data, ENOEXEC, b""
    yield "header hints", image(load, ident=b"\x7fELF\1\2\0", size=1, version=0), OK, expected([load])
    yield "no load", image(segment(7)), FAULT, b""
    for label, row in [
        ("file end wraps", segment(offset=MAX - 4095)),
        ("address end wraps", segment(at=MAX - 4095)),
        ("too much file", segment(size=4095)), ("bad page offset", segment(offset=1)),
        ("fixed at zero", segment(at=0)), ("ceiling", segment(at=TOP)),
        ("crossing", segment(at=TOP - 4096, size=4097)),
    ]:
        yield label, image(row), FAULT, b""
    yield "movable at zero", image(segment(at=0), kind=3), OK, expected([segment(at=0)], movable=True, phdr=64)
    yield "last page", image(segment(at=TOP - 4096)), OK, b""
    rows = [load, segment(KINDS["GNU_STACK"]), segment(KINDS["GNU_STACK"], flags=6)]
    yield "last stack clears execute", image(*rows), OK, expected(rows)
    rows = [segment(at=0), segment(3, 176, length=2)]
    yield "path before mapping fault", image(*rows) + b"xx", ENOEXEC, b""
    rows = [segment(at=BASE + 4096), segment(align=3), segment(flags=6), segment(length=0)]
    yield "unordered overlap and empty", image(*rows), OK, expected(rows)
    rows = [segment(offset=4096, at=BASE, length=65536)] + [segment(0)] * 1169
    yield "1170 headers past page one", image(*rows, offset=4099), OK, expected(
        rows, offset=4099, phdr=BASE + 3)
    rows = [load, segment(3, 8192, length=8), segment(3, MAX, length=1), segment(7),
            segment(KINDS["GNU_STACK"], flags=6), segment(KINDS["GNU_PROPERTY"]),
            segment(KINDS["GNU_STACK"], flags=7), segment(KINDS["GNU_PROPERTY"], 42)]
    yield "first path, last stack and property", image(*rows).ljust(8192, b"\0") + b"/x\xff\0abc\0", OK, expected(
        rows, execute=True, prop=8, path_at=8192, length=8, name=b"/x\xff")
    for n in (2, 4096):
        rows = [load, segment(3, 176, length=n)]
        name = b"a" * (n - 1)
        yield f"path of {n}", image(*rows) + name + b"\0", OK, expected(
            rows, path_at=176, length=n, name=name)
    for label, at, length, data, code in [
        ("empty path", 176, 2, bytes(2), EACCES),
        ("short path", 176, 1, b"\0", ENOEXEC), ("large path", 176, 4097, bytes(4097), ENOEXEC),
        ("no terminator", 176, 3, b"a\0b", ENOEXEC), ("short read", 176, 3, b"a\0", EIO),
        ("unreadable path", MAX, 2, b"", EINVAL), ("path end", (1 << 63) - 1, 2, b"", EINVAL),
    ]:
        yield label, image(load, segment(3, at, length=length)) + data, code, b""


def from_readelf(path, report):
    movable = re.search(r"Elf file type is (\w+)", report)[1] == "DYN"
    entry = int(re.search(r"Entry point (0x\w+)", report)[1], 16)
    table = re.search(r"There are (\d+) program headers, starting at offset (\d+)", report)
    count, offset = map(int, table.groups())
    rows, phdr, execute, prop, path_at, length, name = [], None, False, 0, 0, 0, b""
    for line in report.split("Flg Align\n", 1)[1].split("\n\n", 1)[0].splitlines():
        if line.lstrip().startswith("["):
            name = line.split("interpreter: ", 1)[1].removesuffix("]").encode("utf-8", "surrogateescape")
            continue
        kind, off, va, pa, size, mem, *rights, align = line.split()
        bits = sum({"R": 4, "W": 2, "E": 1}[c] for c in "".join(rights))
        row = KINDS[kind], bits, *(int(v, 16) for v in (off, va, pa, size, mem, align))
        rows.append(row)
        if kind == "PHDR":
            phdr = row[3]
        if kind == "INTERP" and not length:
            path_at, length = row[2], row[5]
        if kind == "GNU_STACK":
            execute = bool(bits & 1)
        if kind == "GNU_PROPERTY":
            prop = len(rows)
    if count != len(rows):
        sys.exit(f"{path}: incomplete readelf report")
    if phdr is None:
        phdr = next((r[3] + offset - r[2] for r in rows
                     if r[0] == 1 and r[2] <= offset < r[2] + r[5]), 0)
    # Read only the needed prefix, including all the truncation points.
    with path.open("rb") as f:
        b = f.read(max(1000, offset + 56 * count, path_at + length))
    return str(path), b, OK, expected(rows, movable=movable, entry=entry, offset=offset,
                                     phdr=phdr, execute=execute, prop=prop, path_at=path_at,
                                     length=length, name=name)


def system_files():
    files = []
    for path in sorted(Path("/usr/bin").iterdir()):
        if path.is_file():
            with path.open("rb") as f:
                if f.read(4) == MAGIC[:4]:
                    files.append(path)
    if not files:
        sys.exit("no ELF files in /usr/bin")
    return files


def programs(files):
    for i in range(0, len(files), 64):
        batch = files[i:i + 64]
        report = subprocess.check_output(["readelf", "-lW", *batch], env=dict(os.environ, LC_ALL="C"))
        parts = report.decode("utf-8", "surrogateescape").split("File: ")
        if len(batch) > 1:
            parts = parts[1:]
        for path, part in zip(batch, parts, strict=True):
            yield from_readelf(path, part)


def records(cases):
    return b"".join(struct.pack("<3Q", len(b), code, len(want)) + b + want
                    for _, b, code, want in cases)


def check(program, cases):
    status = subprocess.run([program], input=records(cases), timeout=30).returncode
    if status == 0:
        return
    if len(cases) == 1:
        sys.exit(f"{program}: {cases[0][0]} expected {cases[0][2]}, exit {status}")
    middle = len(cases) // 2
    check(program, cases[:middle])
    check(program, cases[middle:])
    sys.exit(f"{program}: failed only as a batch, exit {status}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system", action="store_true", help="also compare /usr/bin with readelf -lW")
    parser.add_argument("program", nargs="+")
    args = parser.parse_args()
    cases = list(fixtures())
    system = list(programs(system_files())) if args.system else []
    for program in args.program:
        check(program, cases)
        check(program, list(programs([Path(program)])))
        for i in range(0, len(system), 32):
            check(program, system[i:i + 32])
        extra = f" and {len(system)} system programs" if system else ""
        print(f"{program} passed {len(cases)} ELF fixtures, its own image{extra} with cuts")
