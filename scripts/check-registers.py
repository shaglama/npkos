#!/usr/bin/env python3
"""The two unused loads of each width in register_access must survive -O2."""

import re
import subprocess
import sys

code = subprocess.check_output([
    sys.argv[1], "-d", "--no-show-raw-insn", "--x86-asm-syntax=intel", sys.argv[2],
], text=True)
for width, address in (("byte", 0x100000), ("word", 0x100002),
                       ("dword", 0x100004), ("qword", 0x100008)):
    pattern = rf"\bmov(?:zx)?\s+\w+, {width} ptr \[{address:#x}\]"
    count = len(re.findall(pattern, code))
    if count != 2:
        sys.exit(f"{sys.argv[2]}: expected two {width} loads at {address:#x}, found {count}")
print("Both unused register reads survive at all four widths")
