#!/usr/bin/env python3
"""Read the PVH handoff from a stopped Q35 guest, independently of the kernel.

    scripts/build.sh -O2 src/npkos.npk
    research/pvh.py [--cpu max|qemu64|host]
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


def inspect(guest, folder, slot, module):
    def read(address, size):
        output = folder / "physical"
        request(guest, "pmemsave", val=address, size=size, filename=str(output))
        return output.read_bytes()

    start = int.from_bytes(read(slot, 8), "little")
    magic, version, _, count, modules, command, rsdp, table, rows, _ = struct.unpack(
        "<IIIIQQQQII", read(start, 56)
    )
    if magic != 0x336ec578 or version < 1 or not table or not 0 < rows <= 4096:
        raise SystemExit("expected a PVH handoff with a memory map")
    if count != int(module):
        raise SystemExit(f"unexpected module count {count}")
    print(f"  start {start:#x} v{version}, command {command:#x}, RSDP {rsdp:#x}, map {table:#x}")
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


def boot(folder, slot, memory, module, cpu):
    serial = folder / "serial"
    args = [
        "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-no-reboot", "-display", "none",
        "-machine", "q35", "-accel", "kvm" if cpu == "host" else "tcg", "-cpu", cpu,
        "-m", memory, "-kernel", IMAGE, "-append", "pvh-test", "-serial", f"file:{serial}",
        "-qmp", "stdio",
    ]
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
            inspect(guest, folder, slot, module)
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
    args = parser.parse_args()
    slot = start_slot()
    for memory in ("128M", "3G", "6G"):
        for module in (False, True):
            print(memory, "with module" if module else "without module")
            with tempfile.TemporaryDirectory(dir=IMAGE.parent) as folder:
                boot(Path(folder), slot, memory, module, args.cpu)


if __name__ == "__main__":
    main()
