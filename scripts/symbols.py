#!/usr/bin/env python3
"""Make the kernel's read-only name table and check the two links.

    scripts/symbols.py make FIRST.elf TABLE.o
    scripts/symbols.py check FIRST.elf FINAL.elf
"""

import os
import struct
import subprocess
import sys
from pathlib import Path

LLVM = Path(os.environ.get("LLVM_BIN", "/usr/lib/llvm-20/bin"))
LOW = 0xffffffff


class Image:
    def __init__(self, path):
        data = Path(path).read_bytes()
        if data[:6] != b"\x7fELF\x02\x01":
            sys.exit(f"{path}: expected 64-bit little-endian ELF")
        table, = struct.unpack_from("<Q", data, 32)
        size, count = struct.unpack_from("<HH", data, 54)
        self.loaded = 0
        self.segments = []
        executable = {}
        readonly = {}
        for i in range(count):
            kind, flags, offset, address, physical, length, memory = struct.unpack_from(
                "<IIQQQQQ", data, table + i * size
            )
            if kind == 1:  # PT_LOAD
                if length > memory or address != 0xffffffff80000000 + physical:
                    sys.exit(f"{path}: invalid kernel load segment")
                self.segments.append((physical, physical + memory, flags))
                self.loaded += length
                if flags == 5:
                    executable[address] = address + length
                if flags == 4:
                    readonly[address] = data[offset:offset + length]

        listing = subprocess.check_output(
            [LLVM / "llvm-nm", "--defined-only", "--print-size", path], text=True
        )
        self.names = names = {}
        self.text = []
        for line in listing.splitlines():
            value, length, kind, name = line.split(maxsplit=3)
            address = int(value, 16)
            names[name] = address
            if kind in ("t", "T"):
                self.text.append((address, name, int(length, 16)))
        self.text.sort()
        # p_memsz includes .bss. Reserving the whole span also covers alignment gaps.
        self.segments.sort()
        first = self.segments[0][0]
        self.end = max(end for _, end, _ in self.segments)
        if (first != 0x100000 or self.end > 1 << 30
                or names["image_start"] != names["KBASE"] + first
                or names["image_end"] != names["KBASE"] + self.end):
            sys.exit(f"{path}: image bounds disagree with physical load extent or boot mapping")
        if [flags for _, _, flags in self.segments] != [5, 5, 4, 6]:
            sys.exit(f"{path}: expected boot, text, constants and data in order")
        previous = self.segments[0][1]
        for name, (start, stop, _) in zip(
                ("text_start", "constants_start", "data_start"), self.segments[1:]):
            if start % 4096 or start < previous or names[name] != names["KBASE"] + start:
                sys.exit(f"{path}: invalid page boundary at {name}")
            previous = stop
        # The boot segment runs before exception reporting is available.
        self.start = names["high_start"]
        self.stop = executable[self.start]
        first, last = names["kernel_symbols"], names["kernel_symbols_end"]
        self.table = b""
        if first != last:
            for base, segment in readonly.items():
                if base <= first < last <= base + len(segment):
                    self.table = segment[first - base:last - base]
                    break
            else:
                sys.exit(f"{path}: symbol table outside read-only data")

    def encode(self):
        # Each address has the same high half. Store the exclusive end of
        # .text, then a record per distinct entry, keeping common prefixes.
        if self.start >> 32 != LOW or self.stop >> 32 != LOW:
            sys.exit("symbols: code outside the high 4 GiB")
        result = bytearray(struct.pack("<I", self.stop & LOW))
        previous = b""
        last = None
        for address, name, size in self.text:
            if not self.start <= address < self.stop or address == last:
                continue
            if size == 0 and "." in name:  # local assembly labels
                continue
            word = name.encode("ascii")
            if not word or len(word) > 192 or not name.isprintable():
                sys.exit(f"symbols: name won't fit on one line: {name!r}")
            keep = len(os.path.commonprefix([previous, word]))
            suffix = word[keep:]
            result.extend(struct.pack("<IBB", address & LOW, keep, len(suffix)))
            result.extend(suffix)
            previous, last = word, address
        return bytes(result)


def main():
    if len(sys.argv) != 4 or sys.argv[1] not in ("make", "check"):
        sys.exit(__doc__)
    _, action, path, target = sys.argv
    first = Image(path)
    table = first.encode()
    if action == "make":
        # llvm-mc would add an empty, aligned .text and could pad the end of code.
        subprocess.run([
            LLVM / "llvm-objcopy", "-I", "binary", "-O", "elf64-x86-64",
            "--rename-section=.data=.symbols,alloc,load,readonly,data,contents", "-", target,
        ], input=table, check=True)
        return

    final = Image(target)
    if first.text != final.text or first.stop != final.stop:
        sys.exit(f"{target}: text symbols or end of code moved between links")
    if first.table or final.table != table:
        sys.exit(f"{target}: wrong symbol table in loaded image")
    if len(table) * 20 >= first.loaded:
        sys.exit(f"{target}: symbol table takes at least 5% of the original image")
    print(f"{target}: {len(table)} bytes of symbols for {first.loaded} bytes loaded")


if __name__ == "__main__":
    main()
