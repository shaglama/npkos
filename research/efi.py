#!/usr/bin/env python3
"""Check relocation, a changed EFI memory map and a deliberately broken retry on OVMF."""

import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LLVM = Path(os.environ.get("LLVM_BIN", "/usr/lib/llvm-20/bin")).resolve()
OVMF = Path(os.environ.get("OVMF", "/usr/share/OVMF")).resolve()
REPORT = struct.Struct("<8Q")
DESCRIPTOR = struct.Struct("<I4xQQQQ")


def inspect(data, stale):
    if len(data) < REPORT.size:
        raise ValueError("missing EFI report")
    entry, attempts, first, last, allocated, size, stride, version = REPORT.unpack_from(data)
    if not 0 < entry < 128 << 20:
        raise ValueError("the entry did not relocate into guest RAM")
    if stale and (not 2 <= attempts <= 4 or first == last or not allocated or allocated % 4096):
        raise ValueError("expected a new key after the allocation and rejected exit")
    if not stale and (attempts != 1 or first != last or allocated):
        raise ValueError("unexpected retry with an unchanged map")
    if (size != len(data) - REPORT.size or not size or version != 1
            or stride < DESCRIPTOR.size or size % stride):
        raise ValueError("invalid descriptor stream")
    ranges = []
    for offset in range(REPORT.size, len(data), stride):
        kind, start, _, pages, _ = DESCRIPTOR.unpack_from(data, offset)
        end = start + 4096 * pages
        if not pages or start % 4096 or end > 1 << 64:
            raise ValueError("invalid EFI range")
        ranges.append((start, end, kind))
    ranges.sort()
    if any(a[1] > b[0] for a, b in zip(ranges, ranges[1:])):
        raise ValueError("overlapping EFI ranges")
    if stale and not any(a <= allocated < b and kind == 2 for a, b, kind in ranges):
        raise ValueError("final map does not record the new loader page")
    label = "changed" if stale else "unchanged"
    print(f"{label}: entry {entry:#x}, exits {attempts}, keys {first:#x} -> {last:#x}, "
          f"{len(ranges)} descriptors of {stride} bytes, version {version}")


def boot(folder, stale, reuse):
    def run(*args):
        subprocess.run(args, check=True, cwd=folder)

    defines = ["-DCHANGE_MAP=1"] if stale else []
    if reuse:
        defines.append("-DREUSE_KEY=1")
    builds = ((ROOT / ".tools/bin/npkasm", "BOOTX64.EFI"), ("nasm", "reference.efi"))
    for assembler, image in builds:
        obj = image + ".obj"
        run(assembler, "-fwin64", *defines, "-o", obj, ROOT / "research/efi.asm")
        # Even the first byte at the preferred address is outside the guest's RAM.
        run(LLVM / "lld-link", "/entry:probe", "/subsystem:efi_application", "/nodefaultlib",
            "/machine:x64", "/base:0x100000000", "/timestamp:0", "/out:" + image, obj)
    if (folder / "BOOTX64.EFI").read_bytes() != (folder / "reference.efi").read_bytes():
        raise ValueError("npkasm and NASM produced different EFI images")
    run("mformat", "-i", "disk.img", "-C", "-T", "32768", "::")
    run("mmd", "-i", "disk.img", "::/EFI", "::/EFI/BOOT")
    run("mcopy", "-i", "disk.img", "BOOTX64.EFI", "::/EFI/BOOT/")
    (folder / "code.fd").symlink_to(OVMF / "OVMF_CODE_4M.fd")
    shutil.copyfile(OVMF / "OVMF_VARS_4M.fd", folder / "vars.fd")
    guest = subprocess.run([
        "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-no-reboot", "-display", "none",
        "-machine", "q35,accel=tcg", "-cpu", "max", "-m", "128M",
        "-drive", "if=pflash,format=raw,readonly=on,file=code.fd",
        "-drive", "if=pflash,format=raw,file=vars.fd", "-drive", "format=raw,file=disk.img",
        "-debugcon", "file:report", "-device", "isa-debug-exit,iobase=0x501,iosize=4",
    ], cwd=folder, timeout=60)
    # isa-debug-exit encodes the value written by the guest as 2 * value + 1.
    if reuse:
        if guest.returncode != 5 or (folder / "report").stat().st_size:
            raise ValueError(f"expected four rejected exits, got QEMU exit {guest.returncode}")
        print("reused key: all four exits rejected")
        return
    if guest.returncode != 1:
        raise ValueError(f"unexpected QEMU exit {guest.returncode}")
    data = (folder / "report").read_bytes()
    inspect(data, stale)
    (ROOT / "build" / ("efi-changed.bin" if stale else "efi-unchanged.bin")).write_bytes(data)


if __name__ == "__main__":
    (ROOT / "build").mkdir(exist_ok=True)
    for change, broken in ((False, False), (True, False), (True, True)):
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
            boot(Path(directory), change, broken)
