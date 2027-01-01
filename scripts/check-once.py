#!/usr/bin/env python3
"""Check the publication order and the optimized reader with the pinned tools."""

import re
import subprocess
import sys
from pathlib import Path

tool, optimized, *inputs = sys.argv[1:]
for path in map(Path, inputs):
    ir = path.read_text()
    if 'load %"npk.once.Once<Pair>"' in ir:
        sys.exit(f"{path}: field access loads a whole once cell (N16)")
    makers = re.findall(r'^define [^\n]*@"npk\.once\.once_init<Pair, .*?^}', ir, re.M | re.S)
    if len(makers) != 2:
        sys.exit(f"{path}: expected both tested maker types")
    for body in makers:
        if not re.search(r"cmpxchg ptr %\w+, i64 0, i64 %\w+ seq_cst seq_cst", body):
            sys.exit(f"{path}: missing atomic claim")
        if not re.search(r'store atomic i64 0, ptr %\w+ seq_cst, align 8.*?'
                         r'@"npk\.switching\.wake_all".*?'
                         r'store { i8, %"npk\.once_probe\.Pair" } .*?'
                         r'(%\w+) = load i64, ptr @"npk\.once\.READY"\n'
                         r'  store atomic i64 \1, ptr %\w+ seq_cst, align 8.*?'
                         r'@"npk\.switching\.wake_all"', body, re.S):
            sys.exit(f"{path}: expected reset and wake, or payload then publication and wake")

ir = subprocess.check_output([tool, optimized, "-o", "-"], text=True)
reader = re.search(r"^define [^\n]*@npk\.once_probe\.read_pair\(.*?^}", ir, re.M | re.S)
if not reader:
    sys.exit(f"{optimized}: cannot find optimized reader")
body = reader[0]
if (body.count("atomic") != 1 or "cmpxchg" in body or "fence " in body
        or not re.search(r"entry:\n  (%[\w.]+) = load atomic i64, ptr %a0 seq_cst, align 8\n"
                         r"  (%[\w.]+) = icmp eq i64 \1, 1\n  br i1 \2,", body)):
    sys.exit(f"{optimized}: expected one acquire load and a test for readiness")
for line in body.splitlines():
    if "call " in line and not re.search(r"@(llvm\.sadd\.with\.overflow\.i64|npk_raise|npk_trap)\(", line):
        sys.exit(f"{optimized}: unexpected call in ready reader\n{line}")
print(f"{optimized}: once publishes after the slot store and reads with one atomic load")
