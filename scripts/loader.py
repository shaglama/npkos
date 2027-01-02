"""Check the loader test's second ELF image in Q35 RAM after exit."""

import mmap
import struct

from frames import verify_frames
from q35 import MIB
from symbols import Image
from tables import KBASE, NX, WINDOW

PAGE = 4096
BASE = 9 * MIB + PAGE
DIRTY = b"\xa5"
LOAD = struct.Struct("<II6Q")
ACCEPT = {"copy", "bss", "changed"}
BOOTS = {"fixed", "moved", "alias"}
DELTA = BASE - MIB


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
    elif command == "changed":
        file[loads[1][2]] ^= 1
    elif command != "copy" and command not in BOOTS:
        raise ValueError(f"unknown loader test {command!r}")
    ram.truncate(128 * MIB)
    ram.seek(BASE - PAGE)
    ram.write(DIRTY * (size + 2 * PAGE))
    ram.flush()
    return bytes(file), loads, size


def source(memory, payload):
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
    return address


def verify_copy(ram, command, payload, loads, size):
    with mmap.mmap(ram.fileno(), 0, access=mmap.ACCESS_READ) as memory:
        source(memory, payload)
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


def check_tree(memory, root, image, slide, size, temporary):
    """Reconstruct the high image and every alias from the actual table words."""
    seen = set()
    leaves = {}
    start = MIB + slide
    end = start + size
    _, text, constants, data = [p + slide for p, _, _ in image.segments]

    def walk(table, base, level):
        if (table in seen or table % PAGE or not MIB <= table <= len(memory) - PAGE
                or (temporary and not data <= table <= end - PAGE)):
            raise ValueError(f"invalid handoff table {table:#x}")
        seen.add(table)
        span = 1 << (12 + (level - 1) * 9)
        for index, word in enumerate(struct.unpack_from("<512Q", memory, table)):
            if not word:
                continue
            word &= ~0x20  # accessed
            at = base + index * span
            if level == 4 and index >= 256:
                at |= 0xffff000000000000
            if level > 1 and not word & 128:
                if word & ~0x000ffffffffff000 != 3:
                    raise ValueError(f"bad handoff ancestor at {at:#x}")
                walk(word - 3, at, level - 1)
                continue
            if level > 2:
                raise ValueError(f"unexpected large leaf at {at:#x}")
            frame = word & 0x000ffffffffff000
            if frame % span:
                raise ValueError(f"misaligned physical leaf at {at:#x}")
            flags = word & ~(frame | 0x40)
            if word & 2 and frame < data and start < frame + span:
                raise ValueError("writable alias of protected image")
            leaves[at] = span, frame, flags

    walk(root, 0, 4)

    def expect(address, first, stop, flags):
        while first < stop:
            span = PAGE
            if not temporary and not (first | address) % (2 * MIB) and stop - first >= 2 * MIB:
                span = 2 * MIB
            wanted = span, first, flags | (1 if temporary else 0x101) | (128 if span > PAGE else 0)
            actual = leaves.pop(address, None)
            if wanted != actual:
                raise ValueError(f"handoff {address:#x} expected {wanted}, got {actual}")
            address += span
            first += span

    expect(KBASE + text - slide, text, constants, 0)
    expect(KBASE + constants - slide, constants, data, NX)
    expect(KBASE + data - slide, data, end, NX | 2)
    if temporary:
        # Low identity leaves cover only memory above the reserved image.
        cursor = end
        for at, (span, frame, flags) in sorted(leaves.items()):
            if at != cursor or frame != at or flags != NX | 3 | (128 if span > PAGE else 0):
                raise ValueError(f"unexpected temporary alias at {at:#x}")
            cursor += span
        if cursor != 1 << 30:
            raise ValueError("incomplete temporary identity mapping")
    else:
        expect(WINDOW + start, start, data, NX)
        expect(WINDOW + data, data, end, NX | 2)
        for at, (span, frame, flags) in leaves.items():
            if not flags & NX or frame < end and start < frame + span or at >= KBASE:
                raise ValueError(f"unexpected live alias at {at:#x}")


def verify_boot(path, ram, command, payload, size):
    image = Image(path)
    slide = 0 if command == "fixed" else DELTA

    def physical(name):
        if name not in image.names:
            raise ValueError(f"missing handoff symbol {name}")
        return image.names[name] - KBASE + slide

    with mmap.mmap(ram.fileno(), 0, access=mmap.ACCESS_READ) as memory:
        module = source(memory, payload)
        sample = physical("zero_sample")
        if any(memory[sample:sample + 3 * MIB]):
            raise ValueError("nonzero handoff BSS")
        if slide:
            old, = struct.unpack_from("<Q", memory, physical("moved_root"))
            if old != physical("handoff_tables"):
                raise ValueError("wrong temporary root")
            check_tree(memory, old, image, slide, size, True)
        live, = struct.unpack_from("<Q", memory, physical("live_root"))
        check_tree(memory, live, image, slide, size, False)
    verify_frames(path, ram, "128M", "loader_test", acpi=True, slide=slide,
                  payload=(module, len(payload)))
