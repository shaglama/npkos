"""Compare the common record and every reservation with the loader's original inputs."""

from dataclasses import dataclass
from struct import pack, unpack_from

import boot_allocations
import efi
import efi_boot
import efi_exit
from setup_boot import boot_stage, RECORD_BYTES
from setup_image import BASE, PAGE


@dataclass(frozen=True)
class Inputs:
    origin: int
    record: tuple
    rows: list
    command: tuple
    module: tuple
    memory_map: tuple = (0, 0)
    modules: tuple = (0, 0)
    prefix: tuple = ()
    firmware: tuple = ()
    rsdp: int = 0
    base: int = BASE


def line_span(ram, address):
    # The 2,048-byte command limit excludes the terminator.
    if not 0 < address < len(ram):
        raise SystemExit("missing physical command")
    stop = ram.find(b"\0", address, address + 2049)
    if stop < address:
        raise SystemExit("unterminated physical command")
    return address, stop + 1 - address


def pvh(ram):
    # floor_start clears the pointer once the record is copied. Locate the
    # unique Q35 v1 header independently, below the option ROMs.
    header = pack("<II", 0x336ec578, 1)
    low = ram[:0x9fc00]
    if low.count(header) != 1:
        raise SystemExit("expected a unique PVH v1 record")
    start = low.index(header)
    flags, count, modules, line, rsdp, table, n, padding = unpack_from("<II4QII", low, start + 8)
    if (flags or padding or count != 1 or not 1 <= n <= 1024
            or not 0 < table <= len(low) - n * 24 or not 0 < modules <= len(low) - 32):
        raise SystemExit("wrong PVH tables")
    rows = [unpack_from("<QQI", low, table + 24 * i) for i in range(n)]
    module, size, name, reserved = unpack_from("<4Q", low, modules)
    if name or reserved:
        raise SystemExit("unexpected PVH module metadata")
    return Inputs(1, (start, 56), rows, line_span(ram, line), (module, size),
                  (table, n * 24), (modules, 32), rsdp=rsdp)


def setup(ram, physical, extended):
    # In the 64-bit test the zero page is the first page above the PCI
    # hole. QEMU packs those bytes immediately after the low 128 MiB.
    at = 128 << 20 if physical == 1 << 32 else physical
    page = ram[at:at + PAGE]
    if (len(page) != PAGE or page[0x1fe:0x200] != b"\x55\xaa"
            or any(page[0xc0:0xcc]) or not 1 <= page[0x1e8] <= 128):
        raise SystemExit("wrong setup page or high address fields")
    rows = [unpack_from("<QQI", page, 0x2d0 + 20 * i) for i in range(page[0x1e8])]
    node, = unpack_from("<Q", page, 0x250)
    prefix = ()
    if extended:
        if node != 0x700ff8 or unpack_from("<QII", ram, node) != (0, 1, 20):
            raise SystemExit("wrong E820 extension")
        rows.append(unpack_from("<QQI", ram, node + 16))
        prefix = ((node, 36),)
    elif node:
        raise SystemExit("unexpected setup extension")
    line, = unpack_from("<I", page, 0x228)
    rsdp, = unpack_from("<Q", page, 0x70)
    return Inputs(2, (physical, PAGE), rows, line_span(ram, line), unpack_from("<II", page, 0x218),
                  prefix=prefix, rsdp=rsdp)


def verify(ram, output, image, inputs, text, archive):
    record = boot_stage(image) + 8 + inputs.base - BASE
    origin = inputs.origin
    command = text.encode()
    efi.started(output, text)
    line = inputs.command
    if origin != 3 and ram[line[0]:sum(line)] != command + b"\0":
        raise SystemExit("wrong physical command")
    address, size = inputs.module
    if (size != len(archive) or bool(address) != bool(size)
            or ram[address:address + size] != archive):
        raise SystemExit("wrong physical module or archive contents")

    # Compare active fields only. Spans cover physical bytes, even when
    # the copied rows or decoded command have another length.
    rows = record + RECORD_BYTES
    mods = rows + 1024 * 24
    lines = mods + 32 * 40
    taken = lines + 67584 + 8 + 80
    expected = (len(inputs.rows), int(bool(size)), len(inputs.prefix), *inputs.record,
                *inputs.memory_map, *inputs.modules, *line, len(command))
    if (unpack_from("<QIB", ram, record - 8) != (2, origin, int(origin == 1))
            or origin == 1 and unpack_from("<II", ram, record + 8) != (1, 0)
            or unpack_from("<12Q", ram, record + 16) != expected
            or ram[lines:lines + len(command)] != command
            or size and unpack_from("<5Q", ram, mods) != (address, size, 0, 0, 0)):
        raise SystemExit("published boot record differs from the loader")
    if (ram[record + 112] != bool(inputs.rsdp)
            or inputs.rsdp and (unpack_from("<Q", ram, record + 120)[0] != inputs.rsdp
                                or ram[inputs.rsdp:inputs.rsdp + 8] != b"RSD PTR ")
            or origin != 3 and any(ram[record + i] for i in (128, 184, 224))):
        raise SystemExit("wrong firmware fields in the boot record")
    for i, row in enumerate(inputs.rows):
        if unpack_from("<QQI", ram, rows + i * 24) != row:
            raise SystemExit(f"wrong copied memory row {i}")

    held = [*inputs.prefix, (0, BASE), (inputs.base, image.end - BASE), inputs.record,
            inputs.memory_map, line, inputs.modules, *inputs.firmware]
    if size:
        held.extend([(0, 0), inputs.module])
    if [unpack_from("<QQ", ram, taken + 16 * i) for i in range(len(held))] != held:
        raise SystemExit("wrong reservation list before frame rounding")

    # Resolve byte intervals first. A partial page at either end is lost
    # only after all touching usable intervals have been combined.
    claims = [(*row, 0) for row in inputs.rows if row[1]]
    claims.extend((p, n, 2, 0) for p, n in held if n)
    runs = []
    for p, n in efi_boot.MODEL["free_runs"](claims, 0):
        start = (p + PAGE - 1) & -PAGE
        stop = (p + n) & -PAGE
        if start < stop:
            runs.append((start, stop - start))
    efi_exit.check_runs(output, runs)
    root, backing, tables = boot_allocations.verify(ram, taken, runs)
    return f"root {root:#x}, {tables} tables, frame records {backing:#x}"
