#!/usr/bin/env python3
"""Fast checks for the night run, including an edit the layout test must accept."""

from dataclasses import replace
import unittest
from unittest.mock import patch as mock_patch

from plant import ROOT, check, faults, patch, replay, verify


class PlantedFaults(unittest.TestCase):
    def test_inventory(self):
        names = {fault.name for fault in faults()}
        required = {"moved-field", "busy-tss", "unused-load", "swapped-registers",
                    "setup-offset", "e820-last", "grub-entry", "moved-alias", "lost-trail",
                    "double-fault-stack", "lost-limit", "missing-eoi",
                    "kernel-tail", "efi-key", "efi-fixup", "efi-borrow", "efi-pitch",
                    "efi-growth", "efi-path", "efi-frame", "efi-tail", "efi-stale", "efi-option",
                    "first-root",
                    "early-exit", "unqualified-errors", "efi-stride", "boot-count",
                    "setup-cycle", "placement-tail", "pending-turn", "count-width", "count-retry"}
        self.assertFalse(required - names, required - names)

    def test_unique_site(self):
        self.assertEqual(patch("one two", "two", "three"), "one three")
        for before in ("", "gone", "one"):
            with self.subTest(before=before), self.assertRaises(ValueError):
                patch("one one", before, "two")
        with self.assertRaises(ValueError):
            patch("aaa", "aa", "b")

    def test_wrong_failure(self):
        fault = next(item for item in faults() if item.name == "lost-trail")
        verify(fault, fault.expect)
        for problem in (None, "the machine reset itself", fault.expect + " extra",
                        "it wrote\nother\ninstead of\n" + fault.expect):
            with self.subTest(problem=problem), self.assertRaises(RuntimeError):
                verify(fault, problem)

    def test_broken_control(self):
        fault = next(item for item in faults() if item.name == "busy-tss")
        with mock_patch("plant.check", return_value=fault.expect) as check:
            with self.assertRaisesRegex(RuntimeError, "clean test failed"):
                replay(fault)
            check.assert_called_once()

    def test_moved_diagnostic(self):
        fault = next(item for item in faults() if item.name == "pending-turn")
        path = "src/nucleus/preempt_probe.npk"
        lines = (ROOT / path).read_text().splitlines()
        line, = (n for n, text in enumerate(lines, 1) if text.endswith("at: pending_turn"))
        assertion = lines[line - 1]
        moved = replace(fault, file=path, old=assertion, new="\n" + assertion)
        report = f"  at ../../{path}:{line + 1}"
        with mock_patch("plant.check", side_effect=[None, None, report, report]):
            replay(moved)

    def test_short_output(self):
        fault = next(item for item in faults() if item.name == "early-exit")
        verify(fault, fault.expect + "\ninstead of\nok condition\nok number\nok text")
        with self.assertRaises(RuntimeError):
            verify(fault, fault.expect + "\nFAIL text\ninstead of\nok condition\nok number\nok text")

    def test_host_diagnostic(self):
        fault = next(item for item in faults() if item.name == "efi-stride")
        verify(fault, fault.expect)
        with self.assertRaises(RuntimeError):
            verify(fault, "build failed\n" + fault.expect)

    def test_efi_diagnostic(self):
        fault = next(item for item in faults() if item.name == "efi-borrow")
        verify(fault, "ok  OVMF  returned success\n" + fault.expect)
        for problem in (None, "missing EFI fallback marker", fault.expect + " extra"):
            with self.subTest(problem=problem), self.assertRaises(RuntimeError):
                verify(fault, problem)
        with mock_patch("plant.run", return_value=fault.expect) as run:
            with self.assertRaisesRegex(RuntimeError, "could not build the EFI application"):
                replay(fault)
            run.assert_called_once()

    def test_efi_boot_selection(self):
        for name, flag in (("efi-borrow", "--boot"), ("efi-growth", "--boot-initrd"),
                           ("efi-path", "--boot-initrd"), ("efi-key", "--boot-exit"),
                           ("efi-frame", "--boot-exit"), ("efi-stale", "--boot-entry"),
                           ("efi-option", "--boot-managers"), ("first-root", "--boot-compare")):
            fault = next(item for item in faults() if item.name == name)
            with self.subTest(name=name), mock_patch("plant.run", return_value=None) as run:
                self.assertIsNone(check(ROOT, fault, "O2"))
                self.assertEqual(run.call_count, 2)
                run.assert_called_with(ROOT, "scripts/make-image.py", "-O2", flag)

    def test_setup_offset(self):
        fault = next(item for item in faults() if item.name == "setup-offset")
        with mock_patch("plant.run", return_value=None) as run:
            self.assertIsNone(check(ROOT, fault, "O2"))
            run.assert_called_with(ROOT, "scripts/make-image.py", "-O2", "--setup", "--boot")
        with self.assertRaises(RuntimeError):
            verify(fault, "setup64 exit 7")

    def test_host_level(self):
        fault = next(item for item in faults() if item.name == "boot-count")
        message = "npkos: tests/host/reservations_test.npk at -O2 failed with status 13"
        verify(fault, message, "O2")
        with self.assertRaises(RuntimeError):
            verify(fault, message, "O0")

    def test_harmless_edit(self):
        layout = next(item for item in faults() if item.name == "moved-field")
        file = "src/floor/x86_64/layout.toml"
        original = (ROOT / file).read_bytes()
        fault = replace(layout, file=file, old="# Offsets and widths", new="# Positions and widths")
        with self.assertRaisesRegex(RuntimeError, "test passed"):
            replay(fault)
        self.assertEqual((ROOT / file).read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
