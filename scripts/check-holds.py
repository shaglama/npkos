#!/usr/bin/env python3
"""Check the Hold layout, cleanup code and guard atomics before inlining."""

import re
import sys
from pathlib import Path

for path in map(Path, sys.argv[1:]):
    ir = path.read_text()
    if '%"npk.hold.Hold" = type { { ptr, i64, i64 } }' not in ir:
        sys.exit(f"{path}: expected a single three-word string in Hold")
    slot = re.search(r'^define [^\n]*@"npk\.hold\.hold_slot"\(.*?^}', ir, re.M | re.S)
    if not slot or not re.search(r'extractvalue { ptr, i64, i64 } %\w+, 1$', slot[0], re.M):
        sys.exit(f"{path}: Hold no longer reads the length at word one")

    # Follow the actual field drop. Other strings in this kernel can
    # still be owners even if the compiler stops dropping this one.
    drops = dict(re.findall(r'^define internal void @"(npk\.drop\.\d+)"(.*?^})', ir, re.M | re.S))
    field = (r'(%\w+) = getelementptr %"npk\.hold\.Hold", ptr %v, i32 0, i32 0\n'
             r'  call void @"(npk\.drop\.\d+)"\(ptr \1\)')
    cleanup = (r'%cp = getelementptr { ptr, i64, i64 }, ptr %v, i32 0, i32 2\n'
               r'  %cap = load i64, ptr %cp\n'
               r'  %own = icmp ne i64 %cap, 0\n'
               r'  br i1 %own, label %free, label %done\nfree:\n'
               r'  %bp = getelementptr { ptr, i64, i64 }, ptr %v, i32 0, i32 0\n'
               r'  %b = load ptr, ptr %bp\n'
               r'  call void @npk_dalloc\(ptr %b\)')
    if not any((m := re.search(field, body)) and re.search(cleanup, drops.get(m[2], ""))
               for body in drops.values()):
        sys.exit(f"{path}: expected Hold to release word zero when word two is nonzero")
    print(f"{path}: hold layout and compiler cleanup checked")

    # Low levels leave IF alone and use their own atomic operations.
    # Boots on a single CPU cannot establish their memory ordering.
    if path.stem == "lock_test":
        take = re.search(r'^define [^\n]*@"npk\.lock\.take"\(.*?^}', ir, re.M | re.S)
        give = re.search(r'^define [^\n]*@"npk\.unlock\.give_guard"\(.*?^}', ir, re.M | re.S)
        if not take or not re.search(r"cmpxchg ptr %\w+, i64 0, i64 1 seq_cst seq_cst", take[0]):
            sys.exit(f"{path}: expected a strong guard acquisition")
        if not give or not re.search(r"store atomic i64 0, ptr %\w+ seq_cst, align 8", give[0]):
            sys.exit(f"{path}: expected an atomic guard release")
        print(f"{path}: low-level guard atomics checked")

    if path.stem == "sleep_lock_test":
        # A failed acquisition must leave the owner intact. A release
        # may change the word only while its own token still matches.
        for name, operands in ((r"sleep_lock\.claim", r"i64 0, i64 %\w+"),
                               (r"unlock\.give_sleep", r"i64 %\w+, i64 %\w+"),
                               (r"unlock\.give_sleep", r"i64 %\w+, i64 0")):
            body = re.search(rf'^define [^\n]*@"npk\.{name}"\(.*?^}}', ir, re.M | re.S)
            if not body or not re.search(rf"cmpxchg ptr %\w+, {operands} seq_cst seq_cst", body[0]):
                sys.exit(f"{path}: expected an atomic sleeping guard transition in {name}")
        print(f"{path}: sleeping guard atomics checked")

    if path.stem == "ref_test":
        # cell_place reads the first word following the optional tag.
        if '%"npk.cells.Cell" = type { i64, { i8, { ptr, ptr } } }' not in ir:
            sys.exit(f"{path}: expected a count followed by an optional trait object")
        for name in ("add_owner", "return_cell"):
            function = re.search(r'^define [^\n]*@"npk\.cells\.' + name + r'"\(.*?^}', ir, re.M | re.S)
            if not function or not re.search(
                    r"cmpxchg ptr %\w+, i64 %\w+, i64 %\w+ seq_cst seq_cst", function[0]):
                sys.exit(f"{path}: expected a strong atomic count change in {name}")
        print(f"{path}: cell layout and owner atomics checked")
