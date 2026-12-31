#!/usr/bin/env python3
"""Check the instructions as well as the live tests' independent flush trace."""

import re
import subprocess
import sys

for image in sys.argv[2:]:
    code = subprocess.check_output([
        sys.argv[1], "-d", "--no-show-raw-insn", "--x86-asm-syntax=intel", image,
    ], text=True)
    # Ignore instruction addresses and register allocation. Require both
    # writes to CR4 so a global flush cannot quietly leave PGE disabled.
    ops = re.sub(r"^[0-9a-f]+:[ \t]+", "", code, flags=re.M)
    toggle = (r"^mov\s+(\w+), cr4\nmov\s+(\w+), \1\nxor\s+\2, 0x80\n"
              r"mov\s+cr4, \2\nmov\s+cr4, \1$")
    if not re.search(r"^invlpg\s+", ops, re.M) or not re.search(toggle, ops, re.M):
        sys.exit(f"{image}: missing INVLPG or CR4.PGE toggle and restore")
    print(f"{image}: individual and global invalidation instructions present")
