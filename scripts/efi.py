"""Run BOOTX64.EFI on disposable media. Check the kernel and return paths."""

from mmap import ACCESS_READ, mmap
import os
from pathlib import Path
import shutil
from struct import Struct
import subprocess
from tempfile import TemporaryDirectory

from efi_options import check, packet, LINE
from efi_tables import live
import efi_initrd

OVMF = Path(os.environ.get("OVMF", "/usr/share/OVMF")).resolve()
MARKER = b"npkos EFI ready\r\n"
REPORT = Struct("<QQQQI")
LOAD_ERROR = (1 << 63) + 1
UNSUPPORTED = (1 << 63) + 3


def started(output, text):
    lines = output.replace(b"\r", b"").splitlines()
    for marker in (b"npkos: Nitpick on the bare machine", b'command line: "' + text.encode() + b'"'):
        if sum(line.endswith(b"] " + marker) for line in lines) != 1:
            raise SystemExit(f"missing kernel message {marker!r} in {output[-768:]!r}")


def volume(folder, image):
    (folder / "BOOTX64.EFI").write_bytes(image)
    subprocess.run(["mformat", "-i", "disk.img", "-C", "-T", "32768", "::"],
                   cwd=folder, check=True)
    subprocess.run(["mmd", "-i", "disk.img", "::/EFI", "::/EFI/BOOT"],
                   cwd=folder, check=True)
    subprocess.run(["mcopy", "-i", "disk.img", "BOOTX64.EFI", "::/EFI/BOOT/"],
                   cwd=folder, check=True)


def run_disk(folder, firmware, display, capture, cpu="max", *, kvm=False):
    (folder / "code.fd").symlink_to(firmware / "OVMF_CODE_4M.fd")
    shutil.copyfile(firmware / "OVMF_VARS_4M.fd", folder / "vars.fd")
    command = [
        "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-no-reboot",
        "-display", "none", "-machine", "q35,accel=kvm" if kvm else "q35,accel=tcg",
        "-cpu", "host" if kvm else cpu, "-m", "128M",
        "-drive", "if=pflash,format=raw,readonly=on,file=code.fd",
        "-drive", "if=pflash,format=raw,file=vars.fd", "-drive", "format=raw,file=disk.img",
        "-serial", "stdio",
    ]
    if display:
        command.extend(["-device", "VGA"])
    command.extend(["-debugcon", "file:report", "-device",
                    "isa-debug-exit,iobase=0x501,iosize=4"])
    if capture:
        command[command.index("-machine") + 1] += ",memory-backend=guestmem"
        command.extend(["-object", "memory-backend-file,id=guestmem,size=128M,"
                        "share=on,mem-path=ram.bin"])
    return subprocess.run(command, cwd=folder, stdout=subprocess.PIPE, timeout=60)


def boot(image, label, expected=None, fixed_up=True, options=b"", *, tables=None, display=False,
         initrd=None, exit_check=None, cpu="max"):
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        volume(folder, image)
        guest = run_disk(folder, OVMF, display, exit_check is not None, cpu)
        data = (folder / "report").read_bytes()
        if expected is None:
            if guest.returncode != 1 or MARKER not in guest.stdout or data:
                raise SystemExit(f"{label}: QEMU exit {guest.returncode}, {guest.stdout[-768:]!r}")
            started(guest.stdout, options.decode("utf-16le").rstrip("\0"))
            print(f"ok  OVMF  {label} reached the normal kernel")
            return
        if exit_check is not None:
            if guest.returncode == 5 and b"npkos: EFI invalid start record" in guest.stdout:
                from efi_exit import REPORT as EXIT_REPORT
                row = EXIT_REPORT.unpack_from(data)
                if row[13] == 2 and row[10] == row[11] != row[3]:
                    raise SystemExit("EFI kernel refused the previous key with the refreshed map")
            if guest.returncode == 11 and not data and MARKER in guest.stdout:
                raise SystemExit("EFI loader rejected a wrong kernel frame and released the claim")
            if guest.returncode == 9 and data == b"stale" and MARKER in guest.stdout:
                raise SystemExit("EFI exit resubmitted the stale key")
            if guest.returncode != 1 or MARKER not in guest.stdout:
                raise SystemExit(f"{label}: QEMU exit {guest.returncode}, report {data[:128]!r}, {guest.stdout[-768:]!r}")
            with (folder / "ram.bin").open("rb") as file:
                with mmap(file.fileno(), 0, access=ACCESS_READ) as ram:
                    result = exit_check(data, ram, guest.stdout)
                    print(f"ok  OVMF  {label}, {result}")
            return
        if initrd is not None and guest.returncode == 3 and data == bytes(32):
            raise SystemExit("EFI lookup missed the installed initramfs provider")
        if initrd is not None and guest.returncode == 1:
            data = efi_initrd.live(initrd, data, expected == 0)
        stop = REPORT.size + len(options)
        if guest.returncode != 1 or len(data) < stop or (expected != 0 and len(data) != stop):
            raise SystemExit(f"{label}: QEMU exit {guest.returncode}, report {data[:64]!r}")
        status, entry, pointer, address, size = REPORT.unpack_from(data)
        if not 0 < entry < 128 << 20 or pointer != (entry if fixed_up else 0x100001000):
            raise SystemExit(f"{label}: entry {entry:#x}, relocated pointer {pointer:#x}")
        if status != expected or (MARKER in guest.stdout) != (expected in (0, UNSUPPORTED)):
            raise SystemExit(f"{label}: status {status:#x}, console {guest.stdout[-512:]!r}")
        saved = data[REPORT.size:stop]
        if saved != options:
            raise SystemExit("EFI command changed when the caller reused its options")
        if size != len(saved) or address != (entry + 8192 + 20 if saved else 0):
            raise SystemExit(f"{label}: invalid command span {address:#x}, {size} bytes")
        detail = ""
        if expected == 0:
            if len(data) < stop + 212 or tables is None:
                raise SystemExit(f"{label}: missing EFI tables or decoder")
            detail = ", " + live(tables, data[stop:], display)
        print(f"ok  OVMF  {label}, entry {entry:#x}, pointer {pointer:#x}, status {status:#x}{detail}")
        return saved, address


def verify_options(program, manager, tables):
    for label, text in (("UTF-16 options", "quiet café=界 🗺"), ("full command", "x" * LINE)):
        original = (text + "\0").encode("utf-16-le")
        saved, address = boot(manager(original), label, 0, options=original, tables=tables)
        check(program, packet(saved, text.encode(), start=address), label)
    boot(manager(b"x\0y"), "odd option length", LOAD_ERROR)
    boot(manager(bytes(2 * (LINE + 2))), "overlong options", LOAD_ERROR)
    text = "init=/init"
    original = (text + "\0").encode("utf-16-le")
    saved, address = boot(manager(original), "VGA with command", 0, options=original,
                          tables=tables, display=True)
    check(program, packet(saved, text.encode(), start=address), "VGA command")
    # Check preparation and return with a provider before the ownership probe.
    boot(manager(b"", 1), "initramfs preparation and return", 0, tables=tables)
    boot(manager(b"", 5), "oversized initramfs discovery", LOAD_ERROR)


def verify_initrd(host, level, manager):
    tables = host / ("efi_tables_test." + level)
    initrd = host / ("efi_initrd_test." + level)
    for label, reply in (("grown reply", 2), ("short reply", 3), ("failed read", 4)):
        boot(manager(b"", reply), "initramfs " + label, LOAD_ERROR, initrd=initrd)
    for display in (False, True):
        for text in ("", "quiet café=界 🗺"):
            original = (text + "\0").encode("utf-16-le") if text else b""
            label = "initramfs" + (" with command" if text else "")
            saved, address = boot(manager(original, 1), label, 0, options=original,
                                  tables=tables, display=display, initrd=initrd)
            check(host / ("efi_options_test." + level), packet(saved, text.encode(), start=address),
                  label)


def verify_prefix(image, original, probe, sections):
    # Appending the test caller can use another file sector. All original
    # bytes still have to appear at the same relative virtual addresses.
    if sections.keys() != original.keys():
        raise SystemExit("test caller changed the EFI section set")
    for name, (_, offset, length, rva) in original.items():
        _, start, size, address = sections[name]
        if (address != rva or (size < length if name == b".text" else size != length)
                or image[offset:offset + length] != probe[start:start + length]):
            raise SystemExit(f"test caller changed {name!r}")


def verify(image, original, trial, layout, probe, sections, tables):
    verify_prefix(image, original, trial, layout)
    verify_prefix(image, original, probe, sections)
    boot(image, "EFI/BOOT/BOOTX64.EFI")
    boot(image, "CPU without SMAP", cpu="max,-smap")
    boot(probe, "CPU without SYSCALL", UNSUPPORTED, cpu="max,-syscall")
    boot(trial, "returned success", 0, tables=tables)
    boot(trial, "VGA display", 0, tables=tables, display=True)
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
