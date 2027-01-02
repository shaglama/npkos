#!/usr/bin/env python3
"""Exercise the checks of the kernel copy and early physical allocations."""

import struct
import tempfile
import unittest

from boot_allocations import GRANT_OFFSET, RUN_OFFSET, TABLE_OFFSET, allocate, verify
from frames import LARGE, NX, RECORD, RECORDS
from loader import BASE, DIRTY, PAGE, verify_copy
from q35 import MIB

SOURCE = 96 * MIB
FILE = b"ABCD"
LOADS = [(1, 5, 0, 0, MIB, 2, 2, PAGE),
         (1, 6, 2, 0, MIB + PAGE, 2, 3, PAGE)]


class KernelCopy(unittest.TestCase):
    def write(self, address, data):
        self.ram.seek(address)
        self.ram.write(data)
        self.ram.flush()

    def setUp(self):
        self.ram = tempfile.TemporaryFile()
        self.addCleanup(self.ram.close)
        self.ram.truncate(128 * MIB)
        self.write(4096, struct.pack("<4IQ", 0x336ec578, 1, 0, 1, 8192))
        self.write(8192, struct.pack("<QQ", SOURCE, len(FILE)))
        self.write(SOURCE, FILE)
        self.write(BASE - PAGE, DIRTY * (4 * PAGE))

    def verify(self, command):
        verify_copy(self.ram, command, FILE, LOADS, 2 * PAGE)

    def test_accepted(self):
        self.write(BASE, b"AB".ljust(PAGE, b"\0") + b"CD".ljust(PAGE, b"\0"))
        self.verify("copy")
        self.write(SOURCE + PAGE, FILE)  # A second intact file cannot hide a damaged module.
        for offset, message in [(-1, "outside"), (0, "file bytes"), (2, "gap"),
                                (PAGE + 2, "kernel tail"), (PAGE + 3, "page padding"),
                                (2 * PAGE, "outside"), (SOURCE - BASE, "module changed")]:
            with self.subTest(offset=offset):
                self.ram.seek(BASE + offset)
                prior = self.ram.read(1)
                self.write(BASE + offset, b"!")
                with self.assertRaisesRegex(ValueError, message):
                    self.verify("copy")
                self.write(BASE + offset, prior)

    def test_refused(self):
        self.verify("short")
        self.write(BASE + 2 * PAGE - 1, b"\0")
        with self.assertRaisesRegex(ValueError, "refused image changed destination"):
            self.verify("short")


class EarlyTables(unittest.TestCase):
    def test_gaps(self):
        # Equal candidates in reverse order. The longest gap has room
        # for two MiB but cannot hold an aligned frame table.
        gaps = [(8 * MIB, 10 * MIB), (PAGE, 3 * MIB), (4 * MIB, 6 * MIB)]
        self.assertEqual(allocate(gaps, LARGE), 4 * MIB)
        self.assertEqual(allocate(gaps, PAGE), PAGE)
        self.assertEqual(allocate(gaps, LARGE), 8 * MIB)
        with self.assertRaisesRegex(SystemExit, "no free extent"):
            allocate(gaps, LARGE)

    def test_allocations(self):
        # One run, no extra window or image directories. The first 257
        # allocations put the next aligned backing block at 4 MiB.
        ram = bytearray(12 * MIB)
        taken = 4096
        root, backing, directory = MIB, 4 * MIB, 6 * MIB
        runs = [(root, len(ram) - root)]
        struct.pack_into("<4Q", ram, taken - 88, 2, len(ram), 1, 1)
        struct.pack_into("<2Q", ram, taken + RUN_OFFSET, *runs[0])
        struct.pack_into("<5Q", ram, taken + TABLE_OFFSET, 3, root, len(ram), 0, 4)
        for i in range(256):
            struct.pack_into("<Q", ram, root + 2048 + 8 * i, (root + (i + 1) * PAGE) | 3)
        parent = root + (((RECORDS >> 39) & 511) - 255) * PAGE
        struct.pack_into("<Q", ram, parent, directory | 0x23)
        struct.pack_into("<Q", ram, directory, backing | NX | 0x1e3)
        offset = taken + GRANT_OFFSET
        struct.pack_into("<Q", ram, offset - 8, 3)
        for i, (a, b, kind) in enumerate(((root, root + 257 * PAGE, 0),
                                          (backing, directory, 1),
                                          (directory, directory + PAGE, 0))):
            struct.pack_into("<3Q", ram, offset + i * 24, a, b, kind)
            for page in range(a, b, PAGE):
                struct.pack_into("<IB", ram, backing + page // PAGE * RECORD.size, 1, 3 + kind)
        self.assertEqual(verify(ram, taken, runs), (root, backing, 258))
        for at, reason in ((taken + RUN_OFFSET, "free runs"), (root + 2048, "upper directory"),
                           (parent, "backing"), (directory, "backing"), (offset, "grants"),
                           (backing + root // PAGE * RECORD.size, "owner")):
            with self.subTest(at=at):
                ram[at] ^= 1
                with self.assertRaisesRegex(SystemExit, reason):
                    verify(ram, taken, runs)
                ram[at] ^= 1


if __name__ == "__main__":
    unittest.main()
