#!/usr/bin/env python3
"""Check both optimized shared page copies while the compiler and LLVM are pinned."""

import re
import subprocess
import sys

tool, path = sys.argv[1:]
ir = subprocess.check_output([tool, path, "-o", "-"], text=True)
for name, load, store in (
    ("page_read", "load volatile", "store"),
    ("page_write", "load", "store volatile"),
):
    function = re.search(rf"^define [^\n]*@npk\.page\.{name}\(.*?^}}", ir, re.M | re.S)
    if not function:
        sys.exit(f"{path}: cannot find the optimized {name} loop")

    # A boot can check values, but two ordinary loads could also see
    # the expected byte. Require one sample and follow it to its store.
    body = function[0]
    accesses = re.findall(r"\b(?:load|store)(?: volatile)? i8\b", body)
    sample = re.search(rf"(%[\w.]+) = {load} i8, ptr ", body)
    if (accesses != [load + " i8", store + " i8"] or not sample
            or f"{store} i8 {sample[1]}, ptr " not in body):
        sys.exit(f"{path}: expected a single byte {load} and matching {store} in {name}")
print(f"{path}: both page copies use a single volatile access per byte")
