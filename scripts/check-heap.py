#!/usr/bin/env python3
"""Check the compiler calls and lock ordering before inlining hides them."""

import re
import subprocess
import sys
from pathlib import Path

for path in map(Path, sys.argv[2:]):
    emitted = path.with_suffix(".ll").read_text()
    for name in ("alloc", "alloc_managed", "calloc", "ralloc", "dalloc"):
        if not re.search(rf"call (?:ptr|void) @npk_{name}\(", emitted):
            sys.exit(f"{path}: no compiler call to npk_{name}")

    # Single-CPU boots cannot tell a relaxed operation from a release.
    # Require the pinned compiler's strong CAS and the floor's atomic
    # publication of zero to the word passed as the first argument.
    linked = subprocess.check_output([sys.argv[1], str(path), "-o", "-"], text=True)
    take = re.search(r"^define [^\n]*@npk\.spin\.spin_take\(.*?^}", linked, re.M | re.S)
    acquire = r"cmpxchg ptr %\w+, i64 0, i64 1 seq_cst seq_cst, align 8"
    if not take or not re.search(acquire, take[0]):
        sys.exit(f"{path}: expected a strong sequentially consistent lock acquisition")
    give = re.search(r"^define [^\n]*@npk\.spin\.spin_give\(.*?^}", linked, re.M | re.S)
    if not give or "@npk.door.OP_SPIN_UNLOCK" not in give[0]:
        sys.exit(f"{path}: spin_give lost its unlock operation")
    unlock = (r"^spin_unlock:.*\n  (%\w+) = inttoptr i64 %a to ptr\n"
              r"  store atomic i64 0, ptr \1 release, align 8\n  ret i64 0$")
    if not re.search(unlock, linked, re.M):
        sys.exit(f"{path}: expected an atomic release of the spin lock")
    print(f"{path}: five compiler heap calls and spin lock ordering checked")
