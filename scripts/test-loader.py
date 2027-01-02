#!/usr/bin/env python3
"""Make each part of the post-boot kernel copy check fail independently."""

import struct
import tempfile
import unittest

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


if __name__ == "__main__":
    unittest.main()
