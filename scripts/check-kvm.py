#!/usr/bin/env python3
"""Check the optimized KVM page accesses with the pinned toolchain."""

import re
import subprocess
import sys

tool, path = sys.argv[1:]
ir = subprocess.check_output([tool, path, "-o", "-"], text=True)
function = re.search(r"^define [^\n]*@npk\.kvm\.publication\(.*?^}", ir, re.M | re.S)
if not function:
    sys.exit(f"{path}: cannot find KVM clock registration")
body = function[0]
writes = list(re.finditer(r'asm sideeffect "wrmsr", "[^"]*~\{memory\}[^"]*"'
                          r'\(i32 1263947009, ([^)]*)\)', body))
if len(writes) != 2 or writes[0][1] == "i32 0, i32 0" or writes[1][1] != "i32 0, i32 0":
    sys.exit(f"{path}: expected a registration and disable for MSR 0x4b564d01")
if body.find("@npk.runtime.give_back(") < writes[1].end():
    sys.exit(f"{path}: expected page cleanup after disable")

sample = body[writes[0].end():writes[1].start()]
loads = re.findall(r"(%[\w.]+) = load volatile i32, ptr (%[\w.]+), align 4\b", sample)
if len(loads) != 8 or loads[0][1] != loads[-1][1] or len({ptr for _, ptr in loads}) != 7:
    sys.exit(f"{path}: expected two version reads around six aligned volatile data reads")
comparisons = re.findall(r"icmp eq i32 (%[\w.]+), (%[\w.]+)", sample)
if (loads[0][0], loads[-1][0]) not in comparisons:
    sys.exit(f"{path}: the two version samples must be compared")
print(f"{path}: KVM clock data bracketed by version reads and disabled before cleanup")
