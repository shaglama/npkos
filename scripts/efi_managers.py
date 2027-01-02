"""Boot the checked PE through real EFI managers on disposable FAT disks."""

from mmap import ACCESS_READ, mmap
from pathlib import Path
from struct import Struct, unpack_from
import subprocess
from tempfile import TemporaryDirectory

import boot_compare
import efi
import efi_boot
import efi_exit
import efi_kernel
import efi_tables
from efi_kernel import FIRST, LINK, PAGE, TABLES
from symbols import Image

ROOT = Path(__file__).resolve().parents[1]
MENUS = ROOT / "tests/boot/loaders"
COMMAND = r"initrd=\initramfs npkos=managers"
GRUB = b"npkos GRUB chainloader"
HEADER = Struct(efi_boot.HEADER)


def grub(folder, tools):
    modules = "fat part_gpt part_msdos serial terminal search search_fs_file normal echo halt chain"
    subprocess.run([tools / "bin/grub-mkstandalone", "-d", tools / "lib/grub/x86_64-efi",
                    "-O", "x86_64-efi", "--install-modules=" + modules, "--modules=" + modules,
                    "--locales=", "--fonts=", "--themes=", "-o", "manager.efi",
                    f"boot/grub/grub.cfg={MENUS}/grub-efi.cfg"], cwd=folder, check=True)
    return (folder / "manager.efi").read_bytes()


def media(folder, manager, menu, image, archive):
    # Give firmware just one fallback application. Keep both input files
    # on every disk, even when the manager supplies no LoadFile2 provider.
    efi.volume(folder, manager)
    (folder / "npkos.efi").write_bytes(image)
    (folder / "initramfs").write_bytes(archive)
    copy = ["mcopy", "-i", "disk.img"]
    subprocess.run(copy + ["npkos.efi", "initramfs", "::/"], cwd=folder, check=True)
    if menu:
        (folder / "loader.conf").write_text("default npkos.conf\ntimeout 0\neditor no\n")
        subprocess.run(["mmd", "-i", "disk.img", "::/loader", "::/loader/entries"],
                       cwd=folder, check=True)
        subprocess.run(copy + ["loader.conf", "::/loader/"], cwd=folder, check=True)
        subprocess.run(copy + [MENUS / menu, "::/loader/entries/npkos.conf"], cwd=folder, check=True)
    loaded = subprocess.check_output(copy + ["::/EFI/BOOT/BOOTX64.EFI", "-"], cwd=folder)
    if loaded != manager or loaded == image:
        raise SystemExit("wrong EFI fallback application")


def locate(ram, image):
    # An ordinary application has no test caller and no report port.
    # efi_start derives the slide and saves CR3 before reading the record.
    span = (image.end - FIRST + PAGE - 1) & -PAGE
    delta = image.names["image_delta"] - LINK
    root = image.names["moved_root"] - LINK
    stage = image.names["kernel_state"] - LINK + 5 * 8 + 1024 * 256
    matches = []
    for base in range(FIRST, len(ram) - span - TABLES * PAGE + 1, PAGE):
        if (unpack_from("<Q", ram, base + delta)[0] == base - FIRST
                and unpack_from("<Q", ram, base + root)[0] == base + span
                and unpack_from("<QB", ram, base + stage) == (2, 3)):
            matches.append(base)
    if len(matches) != 1:
        raise SystemExit(f"expected one running EFI kernel, found {matches}")
    base, = matches
    record = base + stage + 8
    work, size = unpack_from("<QQ", ram, record + 40)
    if (not FIRST <= work <= len(ram) - 49 * PAGE or work % PAGE
            or size != HEADER.size):
        raise SystemExit("invalid published EFI workspace")
    return base, base + span, base + image.names["boot_stack_top"] - LINK, record, work


def inputs(ram, record, work, h, raw, display, text):
    app = h[16]
    stride = h[1]
    # Compare what the live kernel published with the original EFI bytes.
    # The host Nitpick test below independently decodes and reserves them.
    tables = app + 3 * PAGE + 4120
    size, = unpack_from("<I", ram, tables)
    if not 212 <= size <= efi_boot.DATA - 4120:
        raise SystemExit("invalid EFI table capture")
    rsdp, screen, address, length = efi_tables.live_values(ram[tables:tables + size], display)
    # These optionals have no counterpart in a BIOS boot record.
    if (unpack_from("<3Q", ram, record + 112) != (1, rsdp, int(display))
            or unpack_from("<8Q", ram, record + 184)
            != (1, work + PAGE, len(raw), stride, 1, 1, address, length)):
        raise SystemExit("wrong published EFI descriptors or firmware tables")
    if screen and unpack_from("<2Q8I", ram, record + 17 * 8) != screen:
        raise SystemExit("wrong published EFI framebuffer")
    rows = [row[:3] for row in efi_boot.MODEL["expected"](raw, stride)]
    source = (app + 3 * PAGE + 20, 2 * (len(text) + 1)) if text else (0, 0)
    prefix = [(app, h[15] - app), (work, 49 * PAGE), (h[11], h[12] * PAGE)]
    if h[7]:
        prefix.append((h[7], h[8] * PAGE))
    table = (work + PAGE, len(raw))
    firmware = [table, (address, length)]
    if screen:
        firmware.append(screen[:2])
    return boot_compare.Inputs(3, (work, HEADER.size), rows, source, (h[7], h[10]),
                               memory_map=table, modules=(work + 56, 32) if h[7] else (0, 0),
                               prefix=tuple(prefix), firmware=tuple(firmware), rsdp=rsdp,
                               base=h[11])


def handoff(ram, output, program, snapshot, image, sections, archive, display, supplied, text):
    kernel = Image(snapshot)
    base, root, stack, record, work = locate(ram, kernel)
    h = HEADER.unpack_from(ram, work)
    size, stride, version, key, first, reads, tries = h[:7]
    module, pages, requested, length = h[7:11]
    end, app, submitted, extra = h[15:]
    if (not 40 <= stride <= size <= 128 * 1024 or size % stride or size // stride > 1024
            or version != 1 or not 1 <= tries <= 4 or not tries <= reads <= 8
            or key != submitted or (tries == 1 and key != first) or extra
            or h[11:15] != (base, (root - base) // PAGE + TABLES, root, stack)
            or not FIRST <= app < end <= len(ram) or app % PAGE
            or end != app + sections[b".reloc"][3] + PAGE):
        raise SystemExit("invalid EFI manager exit or placement")
    for name in (b".text", b".npkos", b".sbat"):
        _, offset, n, rva = sections[name]
        if ram[app + rva:app + rva + n] != image[offset:offset + n]:
            raise SystemExit(f"wrong EFI manager application section {name!r}")

    if supplied:
        if not any(h[7:11]):
            raise SystemExit("systemd-boot passed the initrd option without the archive")
        if (not module or module % PAGE or pages != (len(archive) + PAGE - 1) // PAGE
                or module + pages * PAGE > len(ram) or requested != len(archive)
                or length != len(archive) or ram[module:module + length] != archive):
            raise SystemExit("wrong systemd-boot initramfs allocation or contents")
    elif any(h[7:11]):
        raise SystemExit("unexpected module from the initrd option alone")

    raw = ram[work + PAGE:work + PAGE + size]
    source = inputs(ram, record, work, h, raw, display, text)
    staged = (*h[11:16], app + PAGE, app + sections[b".npkos"][3] + 8)
    efi_kernel.running(snapshot, ram, staged, work, module, pages, length, extra)
    runs = efi_boot.live(program, ram, snapshot, sections, work, staged, raw,
                         submitted, extra, display, text)
    efi_exit.check_runs(output, runs)
    checked = boot_compare.verify(ram, output, kernel, source, text, archive if supplied else b"")
    return f"{size // stride} rows, {len(runs)} free runs, {length} initrd bytes, {checked}"


def verify_managers(folder, host, level, snapshot, image, sections, archive, *, compare, kvm):
    subprocess.run([ROOT / "scripts/loader-tools.sh", "efi", folder / "tools"], check=True)
    tools = folder / "tools/usr"
    systemd = (tools / "lib/systemd/boot/efi/systemd-bootx64.efi").read_bytes()
    cases = [("GRUB chainloader", grub(folder, tools), None, False),
             ("systemd-boot EFI", systemd, "efi.conf", False),
             ("systemd-boot Linux", systemd, "linux.conf", True)]
    if compare:
        cases.append(("direct fallback", None, None, False))
    for label, manager, menu, supplied in cases:
        direct = manager is None
        text = "" if direct else COMMAND
        for display in ((False,) if direct else (False, True)):
            with TemporaryDirectory(dir=folder) as directory:
                disk = Path(directory)
                if direct:
                    efi.volume(disk, image)
                else:
                    media(disk, manager, menu, image, archive)
                guest = efi.run_disk(disk, tools / "share/OVMF", display, True, kvm=kvm)
                output = guest.stdout
                if (guest.returncode != 1 or output.count(efi.MARKER) != 1
                        or output.count(GRUB) != int(not direct and menu is None)
                        or (disk / "report").read_bytes()):
                    raise SystemExit(f"{label} exit {guest.returncode}, {output[-480:]!r}")
                efi.started(output, text)
                with ((disk / "ram.bin").open("rb") as file,
                      mmap(file.fileno(), 0, access=ACCESS_READ) as ram):
                    result = handoff(ram, output, host / ("efi_boot_test." + level), snapshot,
                                     image, sections, archive, display, supplied, text)
                print(f"ok  OVMF  {label} {'VGA' if display else 'headless'}, {result}")
