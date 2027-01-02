#!/usr/bin/env python3
"""Print a raw Linux firmware memory map as TOML. No root or npkos checkout needed."""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import platform
import re

SOURCE = Path("/sys/firmware/memmap")
ENVIRONMENTS = ("physical", "virtual", "unverified")
MAX_ROWS = 2048
TOP = (1 << 64) - 1
FIELDS = {"machine", "environment", "date", "kernel", "source", "redactions"}
KINDS = {"System RAM": 1, "ACPI Tables": 3, "ACPI Non-volatile Storage": 4}


def indices(root):
    names = {p.name for p in root.iterdir()}
    if not 1 <= len(names) <= MAX_ROWS or names != {str(i) for i in range(len(names))}:
        raise ValueError("expected 1 to 2048 consecutive memmap indices beginning at zero")
    return range(len(names))


def read_rows(root):
    rows = []
    for i in indices(root):
        row = [i]
        for name in ("start", "end", "type"):
            with (root / str(i) / name).open("rb") as file:
                value = file.read(130)
            if not value.endswith(b"\n") or len(value) > 129:
                raise ValueError(f"invalid memmap/{i}/{name}")
            row.append(value[:-1].decode("ascii"))
        rows.append(row)
    return rows


def digest(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("ascii")).hexdigest()


def label(value):
    return (isinstance(value, str) and 0 < len(value) <= 256 and value.strip() == value
            and value.isascii() and value.isprintable())


def address(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,16}", value):
        raise ValueError(f"invalid firmware address {value!r}")
    return int(value, 16)


def decode(doc):
    if (doc.keys() != FIELDS | {"rows", "sha256"}
            or not all(label(doc[k]) for k in FIELDS)
            or doc["environment"] not in ENVIRONMENTS
            or date.fromisoformat(doc["date"]).isoformat() != doc["date"]):
        raise ValueError("invalid firmware map provenance")
    rows = doc["rows"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError("invalid firmware map size")
    entries = []
    for i, row in enumerate(rows):
        if (not isinstance(row, list) or len(row) != 4 or type(row[0]) is not int
                or row[0] != i or not label(row[3])):
            raise ValueError(f"invalid firmware row {i}")
        first, last = address(row[1]), address(row[2])
        if last < first or (first == 0 and last == TOP):
            raise ValueError(f"unrepresentable firmware span at row {i}")
        # Keep the inclusive endpoint all the way to the Nitpick test.
        entries.append((first, last, KINDS.get(row[3], 2)))
    if doc["sha256"] != digest(rows):
        raise ValueError("firmware rows changed after capture")
    return entries


def capture(root, machine, environment):
    rows = read_rows(root)
    if rows != read_rows(root) or len(indices(root)) != len(rows):
        raise ValueError("memory map changed during capture")
    fields = dict(machine=machine, environment=environment, date=date.today().isoformat(),
                  kernel=platform.system() + " " + platform.release() + " " + platform.machine(),
                  source=str(root), redactions="none", sha256=digest(rows))
    decode(dict(fields, rows=rows))
    lines = [f"{key} = {json.dumps(value)}" for key, value in fields.items()]
    lines.extend(["", "# Index, start, inclusive end, type", "rows = ["])
    lines.extend(f"    {json.dumps(row)}," for row in rows)
    return "\n".join([*lines, "]", ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--machine", required=True, help="model or nickname without serial numbers")
    parser.add_argument("--environment", choices=ENVIRONMENTS, default="unverified",
                        help="record physical only when booted on known physical hardware")
    args = parser.parse_args()
    try:
        print(capture(SOURCE, args.machine, args.environment), end="")
    except (OSError, ValueError) as error:
        raise SystemExit(f"cannot capture {SOURCE}: {error}")
