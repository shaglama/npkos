#!/usr/bin/env python3
"""Read the PVH handoff from a stopped Q35 guest, independently of the kernel.

    scripts/build.sh -O2 src/npkos.npk
    research/pvh.py [--cpu max|qemu64|host] [--acpi | --numa]
"""

import argparse
import json
import os
import re
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from threading import Timer

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / "build/O2/npkos.elf"
MODULE = bytes(range(251)) * 49 + bytes(range(46))  # 12,345 bytes, partial last frame


def start_slot():
    tool = Path(os.environ.get("LLVM_BIN", "/usr/lib/llvm-20/bin")) / "llvm-nm"
    symbols = subprocess.check_output([tool, IMAGE], text=True)

    def address(name):
        match = re.search(rf"^([0-9a-f]+) \w {name}$", symbols, re.M)
        if not match:
            raise SystemExit(f"{IMAGE} lacks {name}. See the research note for the kernel revision.")
        return int(match[1], 16)

    return address("start_info") - address("KBASE")


def request(guest, command, **arguments):
    guest.stdin.write(json.dumps({"execute": command, "arguments": arguments}) + "\n")
    guest.stdin.flush()
    for line in guest.stdout:
        reply = json.loads(line)
        if "error" in reply:
            raise SystemExit(f"{command} failed: {reply['error']}")
        if "return" in reply:
            return
    raise SystemExit(f"QEMU stopped during {command}")


def inspect(guest, folder, slot, module, expect_root):
    def read(address, size):
        output = folder / "physical"
        request(guest, "pmemsave", val=address, size=size, filename=str(output))
        return output.read_bytes()

    start = int.from_bytes(read(slot, 8), "little")
    if not start:
        # floor_start clears its slot after copying the record. Look
        # below the option ROMs for a unique QEMU version-one record.
        low = read(0, 0x9fc00)
        header = struct.pack("<II", 0x336ec578, 1)
        if low.count(header) != 1:
            raise SystemExit("expected one PVH v1 record in conventional memory")
        start = low.index(header)
    magic, version, _, count, modules, command, rsdp, table, rows, _ = struct.unpack(
        "<IIIIQQQQII", read(start, 56)
    )
    if magic != 0x336ec578 or version < 1 or not table or not 0 < rows <= 4096:
        raise SystemExit("expected a PVH handoff with a memory map")
    if count != int(module):
        raise SystemExit(f"unexpected module count {count}")
    print(f"  start {start:#x} v{version}, command {command:#x}, RSDP {rsdp:#x}, map {table:#x}")
    if expect_root is not None and bool(rsdp) != expect_root:
        raise SystemExit(f"unexpected RSDP address {rsdp:#x}")
    if expect_root:
        pointer = read(rsdp, 20)
        if pointer[:8] != b"RSD PTR " or pointer[15] or sum(pointer) % 256:
            raise SystemExit("expected Q35's revision-zero RSDP")
        root, = struct.unpack_from("<I", pointer, 16)
        header = read(root, 36)
        size, = struct.unpack_from("<I", header, 4)
        if header[:4] != b"RSDT" or not 36 < size <= 4096 or (size - 36) % 4:
            raise SystemExit("unexpected Q35 directory")
        directory = read(root, size)
        if directory[:36] != header or sum(directory) % 256:
            raise SystemExit("inconsistent directory")
        print(f"  RSDP {pointer.hex()}")
        print(f"  RSDT {directory.hex()}")
        minimum = {b"APIC": 44, b"HPET": 56, b"MCFG": 60, b"SPCR": 80,
                   b"SRAT": 48, b"SLIT": 44}
        found = set()
        for address, in struct.iter_unpack("<I", directory[36:]):
            header = read(address, 36)
            name = header[:4]
            if name not in minimum:
                continue
            length, = struct.unpack_from("<I", header, 4)
            if not minimum[name] <= length <= 4096:
                raise SystemExit(f"unexpected Q35 {name!r} size")
            record = read(address, length)
            if record[:36] != header or sum(record) % 256:
                raise SystemExit(f"inconsistent {name!r}")
            found.add(name)
            print(f"  {name.decode()} {address:#x} {record.hex()}")
        if b"APIC" not in found:
            raise SystemExit("no MADT in the Q35 directory")
    ram = 0
    for address, size, kind, _ in struct.iter_unpack("<QQII", read(table, rows * 24)):
        print(f"  {address:#014x} .. {address + size:#014x}  type {kind}")
        if kind == 1:
            ram += size
    print(f"  type 1 bytes {ram}")
    if module:
        address, size, _, _ = struct.unpack("<QQQQ", read(modules, 32))
        if size != len(MODULE) or read(address, size) != MODULE:
            raise SystemExit("module contents differ from the file supplied to QEMU")
        print(f"  descriptor {modules:#x}, module {address:#x}, {size} bytes match")


def boot(folder, slot, memory, module, cpu, machine="q35", smp="1", expect_root=None, numa=False):
    serial = folder / "serial"
    args = [
        "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-no-reboot", "-display", "none",
        "-machine", machine, "-smp", smp,
        "-accel", "kvm" if cpu == "host" else "tcg", "-cpu", cpu,
        "-m", memory, "-kernel", IMAGE, "-append", "pvh-test", "-serial", f"file:{serial}",
        "-qmp", "stdio",
    ]
    if numa:
        args.extend([
            "-object", "memory-backend-ram,size=128M,id=ram0",
            "-object", "memory-backend-ram,size=128M,id=ram1",
            "-numa", "node,nodeid=0,memdev=ram0,cpus=0-1",
            "-numa", "node,nodeid=1,memdev=ram1,cpus=2-3",
            "-numa", "dist,src=0,dst=1,val=23",
            "-numa", "dist,src=1,dst=0,val=29",
        ])
    if expect_root is False:
        rom = subprocess.check_output([ROOT / "scripts/acpi-bios.sh"], text=True).strip()
        args.extend(["-bios", rom])
    if module:
        initrd = folder / "module"
        initrd.write_bytes(MODULE)
        args.extend(["-initrd", initrd])
    # Without isa-debug-exit, the guest stays halted after its last serial line.
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as guest:
        deadline = Timer(30, guest.kill)
        deadline.start()
        try:
            request(guest, "qmp_capabilities")
            while not serial.exists() or b'"pvh-test"\r\n' not in serial.read_bytes():
                if guest.poll() is not None:
                    raise SystemExit("the guest did not print its command line")
                time.sleep(0.01)
            request(guest, "stop")
            inspect(guest, folder, slot, module, expect_root)
            request(guest, "quit")
            if guest.wait() != 0:
                raise SystemExit("QEMU failed to exit normally")
        finally:
            deadline.cancel()
            if guest.poll() is None:
                guest.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu", choices=("max", "qemu64", "host"), default="max",
                        help="host uses KVM, the others use TCG")
    tables = parser.add_mutually_exclusive_group()
    tables.add_argument("--acpi", action="store_true",
                        help="capture the directory fixtures and the map with ACPI off")
    tables.add_argument("--numa", action="store_true", help="capture two proximity domains")
    args = parser.parse_args()
    slot = start_slot()
    if args.numa:
        with tempfile.TemporaryDirectory(dir=IMAGE.parent) as folder:
            boot(Path(folder), slot, "256M", False, args.cpu, smp="4,sockets=2",
                 expect_root=True, numa=True)
        return
    if args.acpi:
        for memory, machine, smp in (("128M", "q35", "1"), ("256M", "q35", "4,sockets=2"),
                                     ("128M", "q35,acpi=off", "1")):
            print(memory, machine, smp)
            with tempfile.TemporaryDirectory(dir=IMAGE.parent) as folder:
                boot(Path(folder), slot, memory, machine == "q35,acpi=off", args.cpu,
                     machine, smp, expect_root=machine == "q35")
        return
    for memory in ("128M", "3G", "6G"):
        for module in (False, True):
            print(memory, "with module" if module else "without module")
            with tempfile.TemporaryDirectory(dir=IMAGE.parent) as folder:
                boot(Path(folder), slot, memory, module, args.cpu)


if __name__ == "__main__":
    main()
