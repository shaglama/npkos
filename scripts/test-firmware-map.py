#!/usr/bin/env python3
"""Check capture and replay input independently of the host compiler."""

from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch

import firmware_map as fm


class Capture(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for i, kind in enumerate(("System RAM", "ACPI Tables", "ACPI Non-volatile Storage",
                                  "reserved", "Reserved", "System RAM (unavailable)")):
            row = self.root / str(i)
            row.mkdir()
            (row / "start").write_text(f"0x{i:02x}00\n")
            (row / "end").write_text(f"0x{i:02X}FF\n")
            (row / "type").write_text(kind + "\n")

    def sample(self):
        return tomllib.loads(fm.capture(self.root, 'test "machine"', "unverified"))

    def test_round_trip(self):
        doc = self.sample()
        self.assertEqual(doc["rows"][0], [0, "0x0000", "0x00FF", "System RAM"])
        self.assertEqual(doc["machine"], 'test "machine"')
        self.assertEqual(fm.decode(doc), [(i * 256, i * 256 + 255, kind)
                                          for i, kind in enumerate((1, 3, 4, 2, 2, 2))])

    def test_changed(self):
        rows = fm.read_rows(self.root)
        with patch.object(fm, "read_rows", side_effect=[rows, rows[:-1]]):
            with self.assertRaisesRegex(ValueError, "changed"):
                self.sample()
        (self.root / "2").rename(self.root / "8")
        with self.assertRaises(ValueError):
            self.sample()

    def test_incomplete(self):
        doc = self.sample()
        for field in doc:
            with self.subTest(field=field), self.assertRaises(ValueError):
                fm.decode({k: v for k, v in doc.items() if k != field})
        doc["rows"].pop()
        with self.assertRaises(ValueError):
            fm.decode(doc)
        (self.root / "0/type").unlink()
        with self.assertRaises(OSError):
            self.sample()

    def test_bounds(self):
        for field, value in (("end", "0x10000000000000000"), ("end", "0x1"),
                             ("start", "-1"), ("start", "0x_100"),
                             ("type", "System RAM\nReserved"), ("type", "")):
            path = self.root / "1" / field
            old = path.read_text()
            path.write_text(value + "\n")
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.sample()
            path.write_text(old)
        (self.root / "0/end").write_text("0xffffffffffffffff\n")
        with self.assertRaises(ValueError):
            self.sample()

    def test_damaged(self):
        doc = self.sample()
        doc["rows"][1][3] = "System RAM"
        with self.assertRaisesRegex(ValueError, "changed"):
            fm.decode(doc)
        for change in ([False, "0x0", "0xff", "Reserved"], [1, "0x0", "0xff", "Reserved"],
                       [0, "0x0", "0xff"]):
            doc = self.sample()
            doc["rows"][0] = change
            doc["sha256"] = fm.digest(doc["rows"])
            with self.subTest(change=change), self.assertRaises(ValueError):
                fm.decode(doc)

    def test_metadata(self):
        for key, value in (("machine", ""), ("date", "2027-02-29"), ("environment", "unknown"),
                           ("redactions", "  "), ("kernel", "two\nlines"), ("source", 12)):
            doc = self.sample()
            doc[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                fm.decode(doc)


if __name__ == "__main__":
    unittest.main()
