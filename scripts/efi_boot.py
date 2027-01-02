"""Check the complete handoff against an independent list of occupied pages."""

from pathlib import Path
from runpy import run_path
from struct import pack, unpack_from
import subprocess
import sys

import efi_tables

MODEL = run_path(str(Path(__file__).with_name("check-efi-map.py")))
PAGE = 4096
APP, WORK, KERNEL, MODULE = (n << 20 for n in (8, 4, 16, 6))
IMAGE = 0x208001
ROOT = KERNEL + 0x209000
STACK = KERNEL + 0x100000
TEXT = "npkos=界 🗺"
OPTIONS = (TEXT + "\0").encode("utf-16le")
DATA = 4120 + 10332
INPUT = 4 * PAGE + 8
HEADER = "<19Q"


def available(work, image, record, raw, system, length, base, size):
    h = unpack_from(HEADER, record)
    rows = list(MODEL["expected"](raw, h[1]))
    live = [(0, 1 << 20), (work, 49 * PAGE), (h[16], h[15] - h[16]),
            (image[0], h[12] * PAGE), (system, length), (base, size),
            (h[7], h[8] * PAGE), (h[18], PAGE if h[18] else 0)]
    for p, n in live:
        if n:
            start = p & -PAGE
            rows.append((start, ((p + n + PAGE - 1) & -PAGE) - start, 2, 0))
    return MODEL["free_runs"](rows, 0)


def packet(work, image, root, stack, record, data, raw, want=None, short=0):
    text = b""
    runs = []
    system = length = rsdp = base = size = 0
    if want is not None:
        text, system, length, rsdp, base, size = want
        text = text.encode()
        runs = available(work, image, record, raw, system, length, base, size)
    prefix = pack("<17Q", work, *image, root, stack, len(record), len(data), len(raw),
                  short, want is not None, len(text), len(runs), system, length, rsdp, base, size)
    return prefix + record + data + raw + text + b"".join(pack("<2Q", *run) for run in runs)


def check(program, case, label):
    result = subprocess.run([program], input=case, timeout=15)
    if result.returncode == 11:
        raise SystemExit("EFI reservation lost the initramfs page tail")
    if result.returncode:
        raise SystemExit(f"{label}: EFI boot test exited {result.returncode}")


def live(program, ram, snapshot, sections, work, staged, raw, submitted, extra, display, text=TEXT):
    # Read the retained objects, including the application's .data after the
    # firmware stack has been abandoned. Check them against the port report.
    from symbols import Image
    kernel, _, root, stack, _, entry, _ = staged
    app = entry - PAGE
    size, offset = sections[b".data"][2:]
    record = ram[work:work + 152]
    data = ram[app + offset:app + offset + INPUT]
    options = (text + "\0").encode("utf-16le") if text else b""
    if (size != DATA or offset != 3 * PAGE or sections[b".npkos"][3] != offset + 4 * PAGE
            or unpack_from("<3Q", record, 128) != (app, submitted, extra)
            or ram[work + PAGE:work + PAGE + len(raw)] != raw
            or unpack_from("<I", data, 16)[0] != len(options)
            or data[20:20 + len(options)] != options):
        raise SystemExit("inconsistent EFI handoff in guest RAM")
    length, = unpack_from("<I", data, 4120)
    if not 212 <= length <= DATA - 4120:
        raise SystemExit("invalid saved EFI table length")
    rsdp, screen, addr, n = efi_tables.live_values(data[4120:4120 + length], display)
    want = (text, addr, n, rsdp, *(screen[:2] if screen else (0, 0)))
    image = (kernel, Image(snapshot).end - (1 << 20))
    check(program, packet(work, image, root, stack, record, data, raw, want), "OVMF")
    if extra:
        # Substitute the initial key after the descriptor array changed.
        stale = record[:24] + record[32:40] + record[32:]
        check(program, packet(work, image, root, stack, stale, data, raw), "stale OVMF key")
    return available(work, image, record, raw, *want[1:3], *want[4:])


def fixtures():
    # Separated loader claims, adjacent descriptors in reverse order and
    # ordinary free RAM containing the firmware table and graphics buffer.
    desc = MODEL["descriptor"]
    rows = [desc(1, APP, 14), desc(2, WORK + PAGE, 48), desc(2, WORK),
            desc(2, MODULE, 2), desc(2, KERNEL, 535), desc(7, 1 << 20, 512),
            desc(2, 3 << 20), desc(7, 20 << 20, 768)]
    raw = MODEL["padded"](rows, 56)
    screen = (0x140010, 96)
    tables = efi_tables.snapshot([(efi_tables.ACPI, 0x8000)],
                                 efi_tables.graphics(base=screen[0]), address=0x1fffc0)
    data = (pack("<QQI", APP + PAGE, APP + 3 * PAGE + 20, len(OPTIONS))
            + OPTIONS.ljust(4100, b"\0") + tables.ljust(10332, b"\0"))
    data = data.ljust(4 * PAGE, b"\0") + pack("<II", 4 * PAGE, 0)
    hdr = [len(raw), 56, 1, 0, 99, 3, 2, MODULE, 2, 4097, 4097, KERNEL, 535,
           ROOT, STACK, APP + 14 * PAGE, APP, 0, 3 << 20]
    want = (TEXT, 0x1fffc0, 120, 0x8000, *screen)

    def case(h=hdr, d=data, m=raw, expected=None, short=0, record=None, work=WORK):
        return packet(work, (KERNEL, IMAGE), ROOT, STACK,
                      pack(HEADER, *h) if record is None else record, d, m, expected, short)

    yield "partial final page", case(expected=want)
    stable = hdr.copy()
    stable[3:11] = [2**64-1, 2**64-1, 1, 1, 0, 0, 0, 0]
    stable[17:] = [2**64-1, 0]
    empty = data[:8] + bytes(4112) + data[4120:]
    yield "no command or module", case(stable, empty, expected=("", *want[1:]))
    # Fill both the row count and the byte capacity. Test the limits
    # separately from the common resolver's 2,048-input capacity.
    more = [desc(0, (32 << 20) + i * PAGE) for i in range(1024 - len(rows))]
    full = MODEL["padded"](rows + more, 128)
    yield "full map", case(h=[len(full), 128] + hdr[2:], m=full, expected=want)
    many = MODEL["padded"](rows + more + [desc(0, 40 << 20)], 48)
    yield "too many rows", case(h=[len(many), 48] + hdr[2:], m=many)
    for i in range(1, 5):
        yield f"short output {i}", case(short=i)
    for i, v in [(0, 0), (0, 131073), (1, 0), (1, 57), (2, 1 + 2**32), (3, 99),
                 (5, 9), (5, 1), (6, 0), (6, 5), (7, WORK), (8, 1), (9, 8193),
                 (10, 4096), (11, APP), (12, 534), (13, ROOT - PAGE), (14, STACK + PAGE),
                 (15, APP + PAGE), (15, APP + 13 * PAGE), (16, WORK), (16, 2**64-1), (17, 99), (18, MODULE + PAGE),
                 (18, 1 << 30), (18, 1), (18, 20 << 20)]:
        h = hdr.copy()
        h[i] = v
        yield f"record {i} = {v}", case(h)
    yield "first key differs on only attempt", case(h=hdr[:6] + [1] + hdr[7:])
    for offset in (0, 8, 16, 4120, 4120 + 92 + 16):
        changed = bytearray(data)
        changed[offset] ^= 1
        yield f"application offset {offset}", case(d=changed)
    yield "unpaired surrogate", case(d=data[:20] + b"\0\xd8" + data[22:])
    yield "shorter ELF", case(d=data[:-8] + pack("<II", 4 * PAGE - 8, 0))
    yield "short data", case(d=data[:-1])
    yield "short map", case(m=raw[:-1])
    yield "short handoff", case(record=pack(HEADER, *hdr)[:-1])
    yield "bad workspace", case(work=(1 << 30) - PAGE)
    for index, row in [(0, desc(2, APP, 14)), (1, desc(2, WORK + PAGE, 47)),
                       (2, desc(2, WORK, 2)), (3, desc(2, MODULE, 1)),
                       (4, desc(2, KERNEL, 534)), (4, desc(2, KERNEL, 535, 0)),
                       (6, desc(7, 3 << 20)), (7, desc(0, MODULE + PAGE))]:
        changed = rows.copy()
        changed[index] = row
        yield f"ownership of row {index}", case(m=MODEL["padded"](changed, 56))


if __name__ == "__main__":
    cases = list(fixtures())
    for label, sample in cases:
        check(sys.argv[1], sample, label)
    print(f"Checked {len(cases)} EFI boot records")
