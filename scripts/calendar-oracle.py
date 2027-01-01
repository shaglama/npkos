#!/usr/bin/env python3
"""Check both UTC conversions against Python's Gregorian calendar."""

import calendar
import datetime
import random
import struct
import subprocess
import sys

SEED = 0x323
ROW = struct.Struct("<H5Bq")


def cases():
    for year in (1601, 1699, 1700, 1800, 1899, 1900, 1969, 1970, 1999, 2000, 2100, 2400, 9999):
        for month in range(1, 13):
            last = calendar.monthrange(year, month)[1]
            yield datetime.datetime(year, month, 1)
            yield datetime.datetime(year, month, last, 23, 59, 59)
    rng = random.Random(SEED)
    for _ in range(100_000):
        year = rng.randint(1601, 9999)
        month = rng.randint(1, 12)
        day = rng.randint(1, calendar.monthrange(year, month)[1])
        yield datetime.datetime(year, month, day, rng.randrange(24), rng.randrange(60),
                                rng.randrange(60))


def check(program, rows):
    payload = struct.pack("<Q", len(rows)) + b"".join(rows)
    code = subprocess.run([program], input=payload, timeout=30).returncode
    if code == 0:
        return
    if len(rows) == 1:
        sys.exit(f"{program} status {code} on {ROW.unpack(rows[0])}, seed {SEED:#x}")
    middle = len(rows) // 2
    check(program, rows[:middle])
    check(program, rows[middle:])
    sys.exit(f"{program} failed only with the complete batch")


if __name__ == "__main__":
    if not sys.argv[1:]:
        sys.exit("usage: calendar-oracle.py HOST_PROGRAM ...")
    rows = [ROW.pack(*d.timetuple()[:6], calendar.timegm(d.timetuple())) for d in cases()]
    for program in sys.argv[1:]:
        for offset in range(0, len(rows), 4096):
            check(program, rows[offset:offset + 4096])
        print(f"{program}: {len(rows)} UTC dates and Unix times agree with Python, seed {SEED:#x}")
