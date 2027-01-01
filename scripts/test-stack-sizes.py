#!/usr/bin/env python3
"""Check coverage, image names, limits and comparisons without running a guest."""

from pathlib import Path
from runpy import run_path
import unittest

sizes = run_path(str(Path(__file__).with_name("stack-sizes.py")))
read_sizes = sizes["read_sizes"]
frame_name = sizes["frame_name"]
check_limits = sizes["check_limits"]
change = sizes["change"]


def symbol(name):
    return {"Symbol": {"Name": {"Name": name}, "Type": {"Name": "Function"},
                       "Section": {"Name": ".text"}}}


def entry(size, *names):
    return {"Entry": {"Size": size, "Functions": list(names)}}


class StackSizes(unittest.TestCase):
    def test_aliases(self):
        data = {"Symbols": [symbol("memcmp"), symbol("bcmp")],
                "StackSizes": [entry(8, "memcmp", "bcmp")]}
        self.assertEqual(read_sizes(data), {"memcmp": 8, "bcmp": 8})

    def test_partial_report(self):
        for rows in ([], [entry(0, "a")], [entry(8, "a", "b"), entry(0, "a")],
                     [entry(8, "a", "b", "unknown")], [entry(-1, "a", "b")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                read_sizes({"Symbols": [symbol("a"), symbol("b")], "StackSizes": rows})

    def test_inlined_probe(self):
        root = Path("tests/kernel/text_test.npk")
        self.assertEqual(frame_name(Path("src/npkos.npk"), "main"), "main")
        self.assertEqual(frame_name(root, "npk_failsafe"), "text_test::npk_failsafe")
        self.assertEqual(frame_name(root, "npk.text_probe.f"), "npk.text_probe.f")
        frames = {"O0": {}, "O2": {"main": (5000, Path("src/npkos.npk")),
                                    frame_name(root, "main"): (4096, root)}}
        errors = check_limits(frames, {"main": {"O2": 5000, "reason": "boot buffers"}})
        self.assertEqual(errors, [f"{root} -O2: text_test::main takes 4096 bytes, limit 1024"])

    def test_limits(self):
        for level, maximum in [("O0", 3072), ("O2", 1024)]:
            with self.subTest(level=level):
                frames = {"O0": {}, "O2": {}}
                frames[level]["f"] = (maximum, "npkos")
                self.assertFalse(check_limits(frames, {}))
                frames[level]["f"] = (maximum + 1, "npkos")
                self.assertTrue(check_limits(frames, {}))
                exception = {"f": {level: maximum + 1, "reason": "local copy"}}
                self.assertFalse(check_limits(frames, exception))
                frames[level]["f"] = (maximum + 2, "npkos")
                self.assertTrue(check_limits(frames, exception))
                self.assertIn("reason", check_limits(frames, {"f": {level: 5000, "reason": " "}})[0])
                self.assertIn("invalid", check_limits(frames, {"f": {"O1": 5000, "reason": "copy"}})[0])
                frames[level]["f"] = (maximum, "npkos")
                self.assertIn("unused", check_limits(frames, exception)[0])

    def test_growth(self):
        self.assertEqual(change(4096, 4000), "+96")
        self.assertEqual(change(16, 32), "-16")
        self.assertEqual(change(0, 0), "+0")
        self.assertEqual(change(4096, None), "new")


if __name__ == "__main__":
    unittest.main()
