"""Reconstruct the frame inventory from Q35, the ELF and the processor's live root."""

import struct

from buddy import BlockModel
from q35 import GIB, MIB, MODULE
from symbols import Image

PAGE = 4096
LARGE = 2 * MIB
CHUNK = 256 * MIB
AREAS = 0xffffc00000000000
RECORDS = 0xffffe00000000000
ADDRESS = 0x000ffffffffff000
NX = 1 << 63
RECORD = struct.Struct("<IBBHQQII")
BLOCK_KERNELS = (
    "buddy_test", "table_test", "flush_test", "areas_test", "slabs_test", "heap_test", "hold_test",
    "lock_lists", "lock_test", "page_test", "ref_test", "reserve_test", "thread_stacks", "threads_test",
)


def verify_frames(path, ram, size, kernel, *, acpi, slide=0, payload=None):
    blocks = kernel in BLOCK_KERNELS
    image = Image(path)
    model = BlockModel() if blocks else None
    low = {"64M": 64 * MIB, "128M": 128 * MIB, "6G": 2 * GIB}[size]
    # The handoff guest retains its entire low loader reservation.
    first = (image.end + slide + PAGE - 1) & -PAGE
    module, length = payload if payload is not None else (low - 0x2c000, len(MODULE))
    after = (module + length + PAGE - 1) & -PAGE
    # Only the ACPI-off guest with the pinned SeaBIOS reports all of
    # low RAM here. The initrd stays at the same address in either case.
    usable = [(first, module), (after, low - 0x20000 if acpi else low)]
    chunks = {0}
    if size == "6G":
        # The two-zone stress guest uses mem=4 GiB + 32 MiB.
        stop = 4 * GIB + 32 * MIB if kernel == "buddy_test" else 8 * GIB
        usable.append((4 * GIB, stop))
        chunks = set(range(8)) | set(range(16, (stop + CHUNK - 1) // CHUNK))

    def read(physical, length):
        # Q35 places consecutive file bytes on either side of the PCI hole.
        ram.seek(physical if physical < low else low + physical - 4 * GIB)
        data = ram.read(length)
        if len(data) != length:
            raise ValueError(f"short read at {physical:#x}")
        return data

    def claim(frame, length):
        if frame % length or not any(a <= frame and frame + length <= b for a, b in usable):
            raise ValueError(f"storage outside free RAM at {frame:#x}")

    tables = {}
    backing = {}
    # Only the live switch test drains on the guarded boot stack. Its
    # six permanent mappings occupy the first slots of three classes.
    stacks = set()
    retained = {}
    if kernel == "threads_test":
        pools = image.names["stack_pools"] - image.names["KBASE"]
        for index, (frame, pages, count) in enumerate(zip(
                struct.unpack("<3Q", read(pools, 24)), (4, 8, 16), (4, 1, 1)), 1):
            claim(frame * PAGE, PAGE)
            retained[frame * PAGE] = 9  # area descriptors
            base = AREAS + (index << 41)
            for slot in range(count):
                first_page = base + (slot * (4 << index) + 1) * PAGE
                stacks.update(first_page + i * PAGE for i in range(pages))
        if len(retained) != 3:
            raise ValueError("repeated stack descriptor frame")

    def visit(table, level, base):
        claim(table, PAGE)
        if table in tables:
            raise ValueError(f"page table used twice at {table:#x}")
        entries = struct.unpack("<512Q", read(table, PAGE))
        if level == 4 and (any(entries[:256]) or not all(word & 1 for word in entries[256:])):
            raise ValueError("expected an empty lower half and all 256 permanent upper children")
        if AREAS <= base < RECORDS:
            if level == 3 and any(entries) and kernel != "threads_test":
                raise ValueError(f"area directory at {base:#x} is still in use after the drain")
            if level < 3 and not any(entries):
                raise ValueError(f"empty stack directory at {base:#x}")
        tables[table] = sum(word & 1 for word in entries)
        for i, word in enumerate(entries):
            if not word & 1:
                continue
            address = base + (i << (12 + 9 * (level - 1)))
            frame = word & ADDRESS
            if AREAS <= address < RECORDS and (level == 1 or word & 128):
                if address not in stacks or word & ~(ADDRESS | 0x60) != NX | 0x303:
                    raise ValueError(f"unexpected stack mapping at {address:#x}")
                claim(frame, PAGE)
                if frame in retained:
                    raise ValueError(f"stack frame used twice at {frame:#x}")
                stacks.remove(address)
                retained[frame] = 8  # owned page
            elif level > 1 and not word & 128:
                if word & ~(ADDRESS | 0x20) != 3:
                    raise ValueError(f"unexpected directory flags at {address:#x}")
                visit(frame, level - 1, address)
            elif RECORDS <= address < RECORDS + 128 * GIB:
                if level != 2 or word & ~(ADDRESS | 0x60) != NX | 0x183:
                    raise ValueError(f"bad frame table leaf at {address:#x}")
                claim(frame, LARGE)
                backing[(address - RECORDS) // LARGE] = frame

    root, = struct.unpack("<Q", read(image.names["live_root"] - image.names["KBASE"] + slide, 8))
    visit(root, 4, 0xffff000000000000)
    if backing.keys() != chunks or len(set(backing.values())) != len(chunks):
        raise ValueError(f"unexpected frame table backing {backing}")
    if stacks or retained.keys() & tables.keys() or any(
            (page & -LARGE) in backing.values() for page in retained):
        raise ValueError("missing stack pages or overlap with tables")
    if any((table & -LARGE) in backing.values() for table in tables):
        raise ValueError("a page table overlaps the frame table")
    if size == "6G" and kernel != "buddy_test" and max(tables) < 4 * GIB:
        raise ValueError("expected the new directory in high RAM")

    # Compare whole records, including zeroed gaps, links, order and flags.
    # Make one chunk at a time. Every table and backing frame must replace
    # exactly one free record, including the last directory allocated.
    def record(kind):
        return RECORD.pack(int(kind in (3, 4)), kind, 0, 0, 0, 0, 0, 0)

    totals = [0] * 10
    for chunk, storage in backing.items():
        start = chunk * CHUNK
        expected = bytearray(LARGE)

        def mark(a, b, kind):
            left, right = max(start, a), min(start + CHUNK, b)
            if left < right:
                count = (right - left) // PAGE
                offset = (left - start) // PAGE * RECORD.size
                expected[offset:offset + count * RECORD.size] = record(kind) * count

        mark(0, 0x9f000, 1)
        mark(MIB, first, 1)
        mark(module, after, 1)
        for a, b in usable:
            mark(a, b, 2)
        for table, count in tables.items():
            if start <= table < start + CHUNK:
                offset = (table - start) // PAGE * RECORD.size
                expected[offset:offset + RECORD.size] = RECORD.pack(1, 3, 0, 0, count, 0, 0, 0)
        for address in backing.values():
            mark(address, address + LARGE, 4)
        for page, kind in retained.items():
            if start <= page < start + CHUNK:
                offset = (page - start) // PAGE * RECORD.size
                expected[offset:offset + RECORD.size] = RECORD.pack(1, kind, 0, 0, 0, 0, 0, 0)
        actual = read(storage, LARGE)
        if model:
            model.chunk(start // PAGE, expected, actual, RECORD)
        if actual != expected:
            byte = next(i for i, (x, y) in enumerate(zip(expected, actual)) if x != y)
            frame = start // PAGE + byte // RECORD.size
            raise ValueError(f"frame {frame:#x} byte {byte % RECORD.size}: "
                             f"expected {expected[byte]}, got {actual[byte]}")
        kinds = actual[4::RECORD.size]
        for kind in (1, 2, 3, 4, 6, 8, 9):
            totals[kind] += kinds.count(kind)
    if model:
        model.check(image, read, trace=kernel == "buddy_test")
    free = sum((b - a) // PAGE for a, b in usable)
    reserved = (0x9f000 + first - MIB + after - module) // PAGE
    if (totals[1] != reserved or sum(totals[2:]) != free or totals[3] != len(tables)
            or totals[4] != len(chunks) * LARGE // PAGE or totals[8] + totals[9] != len(retained)):
        raise ValueError(f"inconsistent frame counts {totals}")
