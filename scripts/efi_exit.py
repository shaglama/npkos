"""Check the final map and the exit attempts recorded by the OVMF caller."""

from pathlib import Path
from runpy import run_path
from struct import Struct
import subprocess

import efi_initrd

REPORT = Struct("<14Q")
ERROR = 1 << 63
PAGE = 4096


def synthetic(data):
    # Status, map calls and exit attempts. Only a failure before the first
    # attempt can return on the firmware stack.
    cases = [
        (2, 4, 4), (7, 1, 1),           # repeated refusal, other exit error
        (0, 3, 2),                      # growth on refresh, then success
        (5, 2, 1), (5, 2, 1), (7, 2, 1),  # too big, no growth, map error
        (5, 8, 0),                      # unending growth before exit
        *[(4, 1, 0)] * 5,               # stride, remainder, version, overrun, empty
        (4, 2, 0), (0, 2, 1),           # too many rows, exact capacity
    ]
    if len(data) != len(cases) * REPORT.size:
        raise SystemExit("incomplete synthetic exit reports")
    for i, (error, reads, tries) in enumerate(cases, 2):
        row = REPORT.unpack_from(data, (i - 2) * REPORT.size)
        status, base, page, submitted, returned, maps, exits, *record = row
        if (status != (ERROR + error if error else 0) or returned != int(tries == 0)
                or (maps, exits) != (reads, tries) or record[5:] != [reads, tries]):
            raise SystemExit(f"wrong EFI service sequence in case {i}: {row}")
        if error:
            if any(record[:4]):
                raise SystemExit(f"published a rejected EFI map in case {i}")
        elif i == 15:
            last = (1 << 64) - 1
            if record[:5] != [131072, 128, 1, last, last] or submitted != last:
                raise SystemExit(f"wrong map at the capacity limit: {row}")
        elif record[:5] != [8192, 64, 1, 0, 37] or submitted != 0:
            raise SystemExit(f"lost the refreshed EFI map after growth: {row}")
    return f"{len(cases)} synthetic service sequences"


def live(host, level, mode, data):
    if mode == 2:
        return synthetic(data)
    if len(data) < REPORT.size:
        raise SystemExit("missing EFI exit report")
    row = REPORT.unpack_from(data)
    status, base, page, submitted, returned, maps, exits = row[:7]
    size, stride, version, key, first, reads, tries = row[7:]
    if (status or returned or reads != maps or tries != exits or tries != mode + 1
            or not tries <= reads <= 8 or submitted != key or (key != first) != bool(mode)
            or bool(page) != bool(mode)):
        raise SystemExit(f"wrong EFI exit sequence: {row}")
    if (not 0 < size <= 128 * 1024 or not 40 <= stride <= size or size % stride
            or size // stride > 1024 or version != 1):
        raise SystemExit(f"bad final EFI map bounds: {row}")
    rest = data[REPORT.size:]
    if len(rest) < efi_initrd.RECORD.size:
        raise SystemExit("missing EFI initramfs after exit")
    address, count, _, _ = efi_initrd.RECORD.unpack_from(rest)
    raw = efi_initrd.live(host / ("efi_initrd_test." + level), rest, True)
    if len(raw) != size:
        raise SystemExit("wrong length for the accepted EFI map")
    model = run_path(str(Path(__file__).with_name("check-efi-map.py")))
    pages = set()
    for offset in range(0, size, stride):
        kind, start, _, n, _ = model["ROW"].unpack_from(raw, offset)
        if kind == 2 and start + n * PAGE <= 128 << 20:
            pages.update(range(start, start + n * PAGE, PAGE))
    claims = [(base, 49), (address, count)] + ([(page, 1)] if mode else [])
    for start, n in claims:
        for p in range(start, start + n * PAGE, PAGE):
            if not p or p % PAGE or p not in pages:
                raise SystemExit(f"missing or overlapping EFI loader page {p:#x}")
            pages.remove(p)
    _, packet = model["case"]("accepted map", raw, stride, held=page or base)
    subprocess.run([host / ("efi_map_test." + level)], input=packet, timeout=10, check=True)
    return f"{tries} exit(s), keys {first:#x} -> {key:#x}, {size // stride} rows of {stride} bytes"
