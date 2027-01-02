"""Check the final map and the exit attempts recorded by the OVMF caller."""

import re
from pathlib import Path
from runpy import run_path
from struct import Struct
import subprocess

import efi_boot
import efi_initrd
import efi_kernel

REPORT = Struct("<14Q")
KERNEL = Struct("<7Q")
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


def check_runs(output, runs):
    free = re.findall(rb"\] memory free (0x[0-9a-f]+) \+(0x[0-9a-f]+)\r?\n", output)
    if not runs or runs != [(int(p, 16), int(n, 16)) for p, n in free]:
        raise SystemExit(f"EFI kernel free ranges {free!r} differ from {runs}")


def live(host, level, mode, data, ram, snapshot, sections, output=None):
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
    if len(data) < REPORT.size + KERNEL.size:
        raise SystemExit("missing EFI kernel allocation")
    staged = KERNEL.unpack_from(data, REPORT.size)
    rest = data[REPORT.size + KERNEL.size:]
    if len(rest) < efi_initrd.RECORD.size:
        raise SystemExit("missing EFI initramfs after exit")
    address, count, _, _ = efi_initrd.RECORD.unpack_from(rest)
    prefix = data[56:REPORT.size] + rest[:efi_initrd.RECORD.size] + data[REPORT.size:REPORT.size + 40]
    if ram[base:base + 128] != prefix:
        raise SystemExit("retained EFI records differ from the exit report")
    raw = efi_initrd.live(host / ("efi_initrd_test." + level), rest, True)
    if len(raw) != size:
        raise SystemExit("wrong length for the accepted EFI map")
    model = run_path(str(Path(__file__).with_name("check-efi-map.py")))
    pages = set()
    code = set()
    for offset in range(0, size, stride):
        kind, start, _, n, _ = model["ROW"].unpack_from(raw, offset)
        if kind in (1, 2) and start + n * PAGE <= len(ram):
            for p in range(start, start + n * PAGE, PAGE):
                if p in code or p in pages:
                    raise SystemExit(f"overlapping EFI loader descriptors at {p:#x}")
                (code if kind == 1 else pages).add(p)
    if output is None:
        kernel = efi_kernel.verify(host, level, snapshot, sections, ram, staged, code)
    else:
        from efi import started
        started(output, efi_boot.TEXT)
        kernel = staged[:2]
        original = efi_initrd.archive()
        if ram[address:address + len(original)] != original:
            raise SystemExit("EFI module changed after kernel startup")
        efi_kernel.running(snapshot, ram, staged, base, address, count, len(original), page)
    claims = [(base, 49), (address, count), kernel] + ([(page, 1)] if mode else [])
    for start, n in claims:
        for p in range(start, start + n * PAGE, PAGE):
            if not p or p % PAGE or p not in pages:
                raise SystemExit(f"missing or overlapping EFI loader page {p:#x}")
            pages.remove(p)
    runs = efi_boot.live(host / ("efi_boot_test." + level), ram, snapshot, sections, base,
                         staged, raw, submitted, page, mode == 0)
    if output is not None:
        check_runs(output, runs)
    _, packet = model["case"]("accepted map", raw, stride, held=page or base)
    subprocess.run([host / ("efi_map_test." + level)], input=packet, timeout=10, check=True)
    return (f"{tries} exit(s), keys {first:#x} -> {key:#x}, {size // stride} rows of {stride} bytes, "
            f"kernel {kernel[0]:#x}, stack top {staged[3]:#x}, root {staged[2]:#x}")
