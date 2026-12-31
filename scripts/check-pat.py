#!/usr/bin/env python3
"""Check the complete register-only PAT transition in the linked image."""

import re
import subprocess
import sys

# Live readback cannot detect an omitted cache or translation flush.
# Check both sides of WRMSR, the no-fill interval and the saved values.
expected = [
    "mov rax, rdi", "mov rdx, rdi", "shr rdx, 0x20", "mov ecx, 0x277",
    "mov r8, cr0", "mov r9, cr4", "mov r10, cr3",
    "mov r11, r8", "bts r11, 0x1e", "btr r11, 0x1d", "mov cr0, r11", "wbinvd",
    "mov r11, r9", "btr r11, 0x7", "mov cr4, r11", "mov cr3, r10",
    "wrmsr", "wbinvd", "mov cr3, r10", "mov cr0, r8", "mov cr4, r9", "ret",
]
for image in sys.argv[2:]:
    code = subprocess.check_output([
        sys.argv[1], "-d", "--no-show-raw-insn", "--x86-asm-syntax=intel",
        "--disassemble-symbols=floor_install_pat", image,
    ], text=True)
    actual = [" ".join(line.split()) for line in re.findall(r"^[0-9a-f]+:[ \t]+(.+)$", code, re.M)]
    for i, instruction in enumerate(expected):
        found = actual[i] if i < len(actual) else "end of code"
        if found != instruction:
            sys.exit(f"{image}: PAT instruction {i + 1} expected {instruction}, got {found}")
    print(f"{image}: PAT cache and translation flushes surround WRMSR")
