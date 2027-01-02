"""Check the loader test's second ELF image in Q35 RAM after exit."""

import mmap
import struct

from q35 import MIB

PAGE = 4096
BASE = 9 * MIB + PAGE
DIRTY = b"\xa5"
LOAD = struct.Struct("<II6Q")
ACCEPT = {"copy", "bss"}


def fixture(path, command, ram):
    """Keep the original headers as the oracle, including for rejected files."""
    file = bytearray(path.read_bytes())
    table, = struct.unpack_from("<Q", file, 32)
    stride, count = struct.unpack_from("<HH", file, 54)
    if stride != LOAD.size or count != 5:
        raise ValueError("expected the note and four kernel loads")
    loads = [LOAD.unpack_from(file, table + i * stride) for i in range(1, count)]
    last = table + 4 * stride
    end = loads[-1][4] + loads[-1][6] - MIB
    size = (end + PAGE - 1) & -PAGE
    if not 0 < loads[-1][5] < loads[-1][6] or not 0 < size < 64 * MIB - BASE - PAGE:
        raise ValueError("need a small kernel with file bytes and BSS in the last load")
    if command == "bss":
        struct.pack_into("<Q", file, last + 32, 0)
    elif command == "bad-flags":
        struct.pack_into("<I", file, last + 4, 7)
    elif command == "no-fit":
        struct.pack_into("<Q", file, last + 40, 128 * MIB)
    elif command == "short":
        del file[table + 5 * stride - 1:]
    elif command == "bad-note":
        file[loads[0][2] + 16] ^= 1
    elif command == "bad-class":
        file[4] = 1
    elif command != "copy":
        raise ValueError(f"unknown loader test {command!r}")
    ram.truncate(128 * MIB)
    ram.seek(BASE - PAGE)
    ram.write(DIRTY * (size + 2 * PAGE))
    ram.flush()
    return bytes(file), loads, size


def verify_copy(ram, command, payload, loads, size):
    with mmap.mmap(ram.fileno(), 0, access=mmap.ACCESS_READ) as memory:
        # Read QEMU's original PVH descriptor as in research/pvh.py.
        # Check the bytes at that address, even if a copy exists elsewhere.
        low = memory[:0x9fc00]
        header = struct.pack("<II", 0x336ec578, 1)
        if low.count(header) != 1:
            raise ValueError("expected one PVH v1 record")
        count, modules = struct.unpack_from("<IQ", memory, low.index(header) + 12)
        if count != 1 or not 0 < modules <= len(low) - 32:
            raise ValueError("expected one PVH module descriptor in low memory")
        address, length = struct.unpack_from("<QQ", memory, modules)
        if (length != len(payload) or not 64 * MIB <= address <= len(memory) - length
                or memory[address:address + length] != payload):
            raise ValueError("kernel module changed")
        if (memory[BASE - PAGE:BASE] != DIRTY * PAGE
                or memory[BASE + size:BASE + size + PAGE] != DIRTY * PAGE):
            raise ValueError("write outside kernel footprint")
        actual = memory[BASE:BASE + size]
    if command not in ACCEPT:
        if actual != DIRTY * size:
            raise ValueError("refused image changed destination")
        return
    cursor = 0
    for _, flags, offset, _, physical, length, span, _ in loads:
        at = physical - MIB
        if command == "bss" and flags == 6:
            length = 0
        if any(actual[cursor:at]):
            raise ValueError("nonzero gap between loads")
        if actual[at:at + length] != payload[offset:offset + length]:
            raise ValueError(f"wrong file bytes at {BASE + at:#x}")
        if any(actual[at + length:at + span]):
            raise ValueError("nonzero kernel tail")
        cursor = at + span
    if any(actual[cursor:]):
        raise ValueError("nonzero page padding")
