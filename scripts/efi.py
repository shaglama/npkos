"""Run BOOTX64.EFI on disposable media. Only the test caller uses QEMU ports."""

import os
from pathlib import Path
from select import select
import shutil
from struct import Struct
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

OVMF = Path(os.environ.get("OVMF", "/usr/share/OVMF")).resolve()
MARKER = b"npkos EFI ready\r\n"
REPORT = Struct("<QQQ")
LOAD_ERROR = (1 << 63) + 1


def fallback(command, folder):
    # The unmodified application returns to the boot manager. Stop emulation
    # on the console marker, without depending on the next firmware choice.
    with subprocess.Popen(command, cwd=folder, stdout=subprocess.PIPE) as guest:
        deadline = monotonic() + 60
        output = bytearray()
        try:
            while MARKER not in output:
                left = deadline - monotonic()
                if left <= 0 or not select([guest.stdout], [], [], left)[0]:
                    raise SystemExit(f"EFI fallback timed out: {output[-512:]!r}")
                block = os.read(guest.stdout.fileno(), 4096)
                if not block or len(output) > 65536:
                    raise SystemExit(f"missing EFI fallback marker: {output[-512:]!r}")
                output.extend(block)
        finally:
            guest.kill()


def boot(image, label, expected=None, fixed_up=True):
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        (folder / "BOOTX64.EFI").write_bytes(image)
        subprocess.run(["mformat", "-i", "disk.img", "-C", "-T", "32768", "::"],
                       cwd=folder, check=True)
        subprocess.run(["mmd", "-i", "disk.img", "::/EFI", "::/EFI/BOOT"],
                       cwd=folder, check=True)
        subprocess.run(["mcopy", "-i", "disk.img", "BOOTX64.EFI", "::/EFI/BOOT/"],
                       cwd=folder, check=True)
        (folder / "code.fd").symlink_to(OVMF / "OVMF_CODE_4M.fd")
        shutil.copyfile(OVMF / "OVMF_VARS_4M.fd", folder / "vars.fd")
        command = [
            "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-no-reboot",
            "-display", "none", "-machine", "q35,accel=tcg", "-cpu", "max", "-m", "128M",
            "-drive", "if=pflash,format=raw,readonly=on,file=code.fd",
            "-drive", "if=pflash,format=raw,file=vars.fd", "-drive", "format=raw,file=disk.img",
            "-serial", "stdio",
        ]
        if expected is None:
            fallback(command, folder)
            print("ok  OVMF  EFI/BOOT/BOOTX64.EFI reached the console")
            return
        command.extend(["-debugcon", "file:report", "-device",
                        "isa-debug-exit,iobase=0x501,iosize=4"])
        guest = subprocess.run(command, cwd=folder, stdout=subprocess.PIPE, timeout=60)
        data = (folder / "report").read_bytes()
        if guest.returncode != 1 or len(data) != REPORT.size:
            raise SystemExit(f"{label}: QEMU exit {guest.returncode}, report {data!r}")
        status, entry, pointer = REPORT.unpack(data)
        if not 0 < entry < 128 << 20 or pointer != (entry if fixed_up else 0x100001000):
            raise SystemExit(f"{label}: entry {entry:#x}, relocated pointer {pointer:#x}")
        if status != expected or (MARKER in guest.stdout) != (expected == 0):
            raise SystemExit(f"{label}: status {status:#x}, console {guest.stdout[-512:]!r}")
        print(f"ok  OVMF  {label}, entry {entry:#x}, pointer {pointer:#x}, status {status:#x}")


def verify(image, original, probe, sections):
    # Appending the test caller can use another file sector. All original
    # bytes still have to appear at the same relative virtual addresses.
    if sections.keys() != original.keys():
        raise SystemExit("test caller changed the EFI section set")
    for name, (_, offset, length, rva) in original.items():
        _, start, size, address = sections[name]
        if (address != rva or (size < length if name == b".text" else size != length)
                or image[offset:offset + length] != probe[start:start + length]):
            raise SystemExit(f"test caller changed {name!r}")
    boot(image, "fallback")
    boot(probe, "returned success", 0)
    _, at, size, _ = sections[b".npkos"]
    changed = bytearray(probe)
    changed[at:at + 4] = b"\xff" * 4
    boot(changed, "overlong kernel", LOAD_ERROR)
    changed = bytearray(probe)
    changed[at + size - 1] ^= 1
    boot(changed, "wrong kernel checksum", LOAD_ERROR)
    changed = bytearray(probe)
    reloc = sections[b".reloc"][1]
    changed[reloc + 8:reloc + 10] = bytes(2)
    boot(changed, "missing DIR64", LOAD_ERROR, fixed_up=False)
