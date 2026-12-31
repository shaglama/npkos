#!/usr/bin/env python3
"""Count the system calls in the traces of trace.sh: count.py DIRECTORY > calls.tsv

One line for each call that some program made: its number, its name, how many programs made
it, and the first of them. The names and numbers come from the headers of the machine."""

import re
import sys
from pathlib import Path

HEADER = Path("/usr/include/x86_64-linux-gnu/asm/unistd_64.h")
numbers = {m[1]: int(m[2]) for m in re.finditer(r"#define __NR_(\w+) (\d+)", HEADER.read_text())}

users = {}
for trace in sorted(Path(sys.argv[1]).glob("*.trace")):
    calls = {
        found[1]
        for line in trace.read_text(errors="replace").splitlines()
        if (found := re.match(r"(?:\d+ +)?([a-z_0-9]+)\(", line))
    }
    new = sorted(calls - users.keys())
    print(f"{trace.stem}: {len(calls)} calls, {len(new)} new: {' '.join(new)}", file=sys.stderr)
    for call in calls:
        users.setdefault(call, []).append(trace.stem)

print("number\tcall\tprograms\tfirst")
for call in sorted(users, key=numbers.get):
    print(numbers[call], call, len(users[call]), users[call][0], sep="\t")
