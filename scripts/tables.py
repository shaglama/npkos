"""Walk the inactive tables in the 6 GiB Q35 test guest after it exits."""

import struct

from q35 import GIB, MIB, MODULE
from symbols import Image

PAGE = 4096
WINDOW = 0xffff800000000000
KBASE = 0xffffffff80000000
NX = 1 << 63


def verify_tables(path, ram, command):
    image = Image(path)

    def read(address, fmt):
        ram.seek(address)
        data = ram.read(struct.calcsize(fmt))
        if len(data) != struct.calcsize(fmt):
            raise ValueError(f"short read at {address:#x}")
        return struct.unpack(fmt, data)

    root, = read(image.names["tested_root"] - KBASE, "<Q")
    edx, = read(image.names["boot_cpuid"] - KBASE + 28, "<I")
    huge = bool(edx & (1 << 26)) and "clearcpuid=pdpe1gb" not in command
    _, text, constants, data = [start for start, _, _ in image.segments]
    end = (image.end + PAGE - 1) & -PAGE
    if data % (2 * MIB) != PAGE or end < data - PAGE + 2 * MIB:
        raise ValueError("expected one protected page before writable data in a 2 MiB extent")
    seen = set()
    leaves = {}

    def walk(table, level, base):
        if table in seen or not end <= table < GIB or table % PAGE:
            raise ValueError(f"repeated or invalid table at {table:#x}")
        seen.add(table)
        span = 1 << (12 + 9 * (level - 1))
        for index, word in enumerate(read(table, "<512Q")):
            if level == 4 and bool(word) != (index >= 256):
                raise ValueError(f"wrong root occupancy at {index}")
            if not word:
                continue
            address = base + index * span
            if level > 1 and not word & 128:
                # Every ancestor must permit writes and execution and deny user access.
                if word & 4095 != 3:
                    raise ValueError(f"bad ancestor {word:#x} at {address:#x}")
                walk(word - 3, level - 1, address)
                continue
            if level == 4 or level == 3 and not huge:
                raise ValueError(f"unsupported leaf at {address:#x}")
            physical = word & ((1 << 52) - span)
            if (WINDOW <= address < KBASE and word & 2
                    and physical < data and physical + span > text):
                raise ValueError(f"writable alias of image frame {max(text, physical):#x}")
            leaves[address] = (span, physical, word ^ physical)

    walk(root, 4, 0xffff000000000000)
    # Build the reference from PT_LOAD and the measured Q35 layout. The
    # one-byte test reservation excludes its entire frame, and no neighbour.
    def expect(base, start, stop, flags):
        while start < stop:
            size = PAGE
            for candidate in (GIB, 2 * MIB):
                if candidate == GIB and not huge:
                    continue
                if start % candidate == 0 and stop - start >= candidate:
                    size = candidate
                    break
            address = base + start
            wanted = (size, start, 0x101 | flags | (128 if size > PAGE else 0))
            actual = leaves.pop(address, None)
            if actual != wanted:
                raise ValueError(f"{address:#x} expected {wanted}, got {actual}")
            start += size

    module = 2 * GIB - 0x2c000
    after = module + ((len(MODULE) + PAGE - 1) & -PAGE)
    expect(WINDOW, 0, 0x9f000, NX | 2)
    expect(WINDOW, MIB, data, NX)
    expect(WINDOW, data, end, NX | 2)
    expect(WINDOW, end, module, NX | 2)
    expect(WINDOW, module, after, NX | 2)
    expect(WINDOW, after, 2 * GIB - 0x20000, NX | 2)
    expect(WINDOW, 4 * GIB, 0x100201000, NX | 2)
    expect(WINDOW, 0x100202000, 8 * GIB, NX | 2)
    expect(KBASE, text, constants, 0)
    expect(KBASE, constants, data, NX)
    expect(KBASE, data, end, NX | 2)
    if leaves:
        raise ValueError(f"unexpected mapping at {min(leaves):#x}")
