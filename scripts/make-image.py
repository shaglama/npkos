#!/usr/bin/env python3
"""Package the kernel as an EFI or x86 setup image, or test the PE reader."""

import argparse
import os
from pathlib import Path
from runpy import run_path
from struct import pack, unpack_from
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID
from zlib import crc32

ROOT = Path(__file__).resolve().parents[1]
LLVM = Path(os.environ.get("LLVM_BIN", "/usr/lib/llvm-20/bin")).resolve()
LIMIT = 8 << 20


class PayloadSizeError(ValueError):
    """A size that the entry would reject before computing its checksum."""


def link(folder, entry, objects):
    subprocess.run([LLVM / "lld-link", "/entry:" + entry, "/subsystem:efi_application",
                    "/nodefaultlib", "/machine:x64", "/base:0x100000000", "/timestamp:0",
                    "/out:app.efi", *objects], cwd=folder, check=True)
    return (folder / "app.efi").read_bytes()


def manager(folder, child, options, provider=0):
    from efi_initrd import archive
    initrd = archive() if provider else b""
    (folder / "child.efi").write_bytes(child)
    (folder / "options.bin").write_bytes(options)
    (folder / "initrd.bin").write_bytes(initrd)
    images = []
    for tool in (ROOT / ".tools/bin/npkasm", "nasm"):
        subprocess.run([tool, "-fwin64", f"-DPROVIDER={provider}",
                        ROOT / "tests/boot/efi/parent.asm", "-o", "parent.obj"],
                       cwd=folder, check=True)
        images.append(link(folder, "manager", ["parent.obj"]))
    if images[0] != images[1]:
        raise SystemExit("npkasm and NASM produced different EFI test managers")
    _, at, length, rva = sections(images[0])[b".data"]
    if (rva != 0x2000 or length != 8 + len(options) + len(initrd)
            or images[0][at + 8:at + length] != options + initrd):
        raise SystemExit("wrong location for the test manager's writable buffers")
    return images[0]


def assemble(folder, kernel, probe=False, provider=False, exit_mode=None, enter=False):
    if not 64 <= len(kernel) <= LIMIT:
        raise PayloadSizeError("EFI payload must occupy 64 bytes through 8 MiB")
    (folder / "payload.elf").write_bytes(kernel)
    images = []
    for tool in (ROOT / ".tools/bin/npkasm", "nasm"):
        objects = []
        sources = [ROOT / "src/floor/x86_64/efi/start.asm"]
        if exit_mode is not None:
            sources.append(ROOT / "tests/boot/efi/exit.asm")
        elif probe:
            sources.append(ROOT / "tests/boot/efi/return.asm")
        for source in sources:
            obj = source.stem + ".obj"
            subprocess.run([tool, "-fwin64", f"-I{sources[0].parent}/", f"-DPROVIDER={int(provider)}",
                            f"-DEXIT_MODE={exit_mode or 0}", f"-DENTER_KERNEL={int(enter)}",
                            f"-DPAYLOAD_CRC={crc32(kernel)}", source,
                            "-o", obj], cwd=folder, check=True)
            objects.append(obj)
        # In the ordinary application the first and only code contribution
        # is .text in start.obj. Get its length independently of the PE header.
        with (folder / objects[0]).open("rb") as source:
            name, code = unpack_from("<8s8xI", source.read(40), 20)
        if name.rstrip(b"\0") != b".text":
            raise SystemExit("missing .text at the start of the Win64 section table")
        entry = "probe" if probe or exit_mode is not None else "efi_main"
        images.append((link(folder, entry, objects), code))
    if images[0] != images[1]:
        raise SystemExit("npkasm and NASM produced different EFI images")
    # Check the externally published identifiers independently of the test manager.
    image, code = images[0]
    _, start, _, _ = sections(image)[b".text"]
    text = image[start:start + code]
    guid = UUID("4006c0c1-fcb3-403e-996d-4a6c8724e06d").bytes_le
    media = UUID("5568e427-68fc-4f3d-ac74-ca555231cc68").bytes_le
    if guid not in text or b"\x04\x03\x14\0" + media + b"\x7f\xff\x04\0" not in text:
        raise SystemExit("missing EFI LoadFile2 protocol or Linux initrd media path")
    return images[0]


def packet(image, kernel, code, accept):
    header = pack("<IIII?", len(image), len(kernel), crc32(kernel), code, accept)
    return header + image + kernel


def check(program, data, label):
    result = subprocess.run([program], input=data, timeout=30)
    if result.returncode:
        raise SystemExit(f"{label}: PE test exited {result.returncode}")


def sections(image):
    pe, = unpack_from("<I", image, 60)
    count, = unpack_from("<H", image, pe + 6)
    size, = unpack_from("<H", image, pe + 20)
    table = pe + 24 + size
    result = {}
    for at in range(table, table + count * 40, 40):
        name, length, rva, _, offset = unpack_from("<8sIIII", image, at)
        result[name.rstrip(b"\0")] = (at, offset, length, rva)
    return result


def flipped(image, at):
    changed = bytearray(image)
    changed[at] ^= 1
    return changed


def mutations(image):
    pe, = unpack_from("<I", image, 60)
    opt = pe + 24
    rows = sections(image)
    for stop in (0, 63, pe, opt, opt + 239, 1023, len(image) - 1):
        yield image[:stop]
    yield image + bytes(512)
    for at in (0, 60, pe, pe + 4, pe + 6, pe + 12, pe + 20, pe + 22):
        yield flipped(image, at)
    for field in (0, 4, 8, 12, 16, 20, 24, 32, 36, 56, 60, 68, 70, 108, 112, 152, 156, 239):
        yield flipped(image, opt + field)
    for row, offset, _, _ in rows.values():
        for field in (0, 7, 8, 12, 16, 20, 24, 32, 36):
            yield flipped(image, row + field)
        for field in (8, 12, 16, 20):
            yield image[:row + field] + b"\xff" * 4 + image[row + field + 4:]
        for permission in (0x20, 0x40, 0x80):
            changed = bytearray(image)
            changed[row + 39] ^= permission
            yield changed
        yield image[:offset]
    # Damage each part of the only relocation, including the padding word.
    reloc = rows[b".reloc"][1]
    for field in range(12):
        yield flipped(image, reloc + field)
    yield image[:reloc + 8] + bytes(4) + image[reloc + 12:]
    for name in (b".data", b".npkos", b".sbat"):
        _, offset, size, _ = rows[name]
        for field in (0, 4, size - 1):
            yield flipped(image, offset + field)


def exercise(folder, program):
    # Envelope fixtures never authorize a kernel allocation.
    (folder / "plan.bin").write_bytes(bytes(8 + 344 + 12))
    kernel = run_path(str(ROOT / "scripts/check-kernel-image.py"))["fixture"]()
    image, code = assemble(folder, kernel)
    check(program, packet(image, kernel, code, True), "linked application")
    cases = [packet(bad, kernel, code, False) for bad in mutations(image)]
    # Same size and checksum in the input record, different last payload byte.
    cases.append(flipped(packet(image, kernel, code, False), -1))
    check(program, b"".join(cases), "malformed applications")
    # The envelope has eight bytes before the payload. Exercise the exact
    # file and memory alignments and the first byte of the next sector/page.
    # These are PE fixtures. A real kernel must also pass kernel_plan.
    for size in (64, 504, 505, 4088, 4089, LIMIT):
        payload = kernel[:size].ljust(size, b"\xa5")
        image, code = assemble(folder, payload)
        check(program, packet(image, payload, code, True), f"payload of {size} bytes")
    for size in (63, LIMIT + 1):
        try:
            assemble(folder, bytes(size))
        except PayloadSizeError:
            pass
        else:
            raise SystemExit(f"accepted a payload of {size} bytes")
    print(f"Checked the linked application, eight payload bounds and {len(cases)} PE refusals")


def build(folder, level, boots, kvm=False):
    output = ROOT / "build" / level / "BOOTX64.EFI"
    output.unlink(missing_ok=True)
    elf = output.with_name("npkos.elf")
    with elf.open("rb") as source:
        kernel = source.read(LIMIT + 1)
    if not 64 <= len(kernel) <= LIMIT:
        raise SystemExit("EFI payload must occupy 64 bytes through 8 MiB")
    # Validate the exact bytes we will embed, even outside the full suite.
    snapshot = folder / "payload.elf"
    snapshot.write_bytes(kernel)
    host = ROOT / "build/host"
    subprocess.run([ROOT / "scripts/check-kernel-image.py", host / ("kernel_image_test." + level),
                    "--images", snapshot], check=True)
    from efi_kernel import plan
    (folder / "plan.bin").write_bytes(plan(snapshot, kernel))
    image, code = assemble(folder, kernel)
    check(host / ("pe_test." + level), packet(image, kernel, code, True), "kernel application")
    if boots:
        from efi import boot as run_boot, verify, verify_initrd, verify_options, verify_prefix
        from efi_boot import OPTIONS
        from efi_exit import live
    if boots == "all":
        trial, _ = assemble(folder, kernel, probe=True)
        refusal, _ = assemble(folder, kernel, probe=True, provider=2)
        tables = host / ("efi_tables_test." + level)
        verify(image, sections(image), trial, sections(trial), refusal, sections(refusal), tables)
        verify_options(host / ("efi_options_test." + level),
                       lambda options, reply=0: manager(folder, trial, options, reply), tables)
        run_boot(manager(folder, image, OPTIONS, 1), "efi_main with initramfs", options=OPTIONS)
    if boots in ("all", "managers", "compare"):
        import efi_managers
        from efi_initrd import archive
        compare = boots != "managers"
        module = archive()
        if compare:
            import boot_routes
            boot_routes.compare(folder, snapshot, efi_managers.COMMAND, module, kvm)
        efi_managers.verify_managers(folder, host, level, snapshot, image, sections(image),
                                     module, compare=compare, kvm=kvm)
    if boots in ("all", "initrd"):
        child, _ = assemble(folder, kernel, probe=True, provider=True)
        verify_prefix(image, sections(image), child, sections(child))
        verify_initrd(host, level, lambda options, reply: manager(folder, child, options, reply))
    for group in ("exit", "entry"):
        if boots not in ("all", group):
            continue
        enter = group == "entry"
        for mode, label in ((1, "changed map"), (0, "stable map"), (2, "exit errors")):
            if enter and mode == 2:
                continue
            child, _ = assemble(folder, kernel, exit_mode=mode, enter=enter)
            verify_prefix(image, sections(image), child, sections(child))
            if enter:
                label = "kernel with " + label
            run_boot(manager(folder, child, OPTIONS, 1), label, 0, display=mode == 0,
                     exit_check=lambda data, ram, output: live(host, level, mode, data, ram, snapshot,
                                                               sections(child), output if enter else None))
    (folder / "BOOTX64.EFI").write_bytes(image)
    (folder / "BOOTX64.EFI").replace(output)
    print(f"Built {output.relative_to(ROOT)} with {len(kernel)} kernel bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--test", type=Path, metavar="PE_TEST")
    for level in ("O0", "O2"):
        mode.add_argument("-" + level, dest="level", action="store_const", const=level)
    parser.add_argument("--setup", action="store_true", help="write a fixed-load bzImage")
    parser.add_argument("--kvm", action="store_true", help="use KVM for setup or boot comparison")
    boots = parser.add_mutually_exclusive_group()
    boots.add_argument("--boot", dest="boots", action="store_const", const="all",
                       help="run the boot tests for the selected image")
    boots.add_argument("--boot-initrd", dest="boots", action="store_const", const="initrd",
                       help="run the LoadFile2 probe alone")
    boots.add_argument("--boot-exit", dest="boots", action="store_const", const="exit",
                       help="run the exit probes alone")
    boots.add_argument("--boot-entry", dest="boots", action="store_const", const="entry",
                       help="boot the kernel with stable and refreshed EFI maps")
    boots.add_argument("--boot-managers", dest="boots", action="store_const", const="managers",
                       help="boot the kernel through GRUB EFI and systemd-boot")
    boots.add_argument("--boot-compare", dest="boots", action="store_const", const="compare",
                       help="compare PVH, setup and EFI records and first allocations")
    args = parser.parse_args()
    if args.kvm and not (args.setup and args.boots or args.boots == "compare"):
        parser.error("--kvm requires --setup --boot or --boot-compare")
    if args.setup and (args.test or args.boots not in (None, "all")):
        parser.error("--setup requires a kernel level and accepts only --boot")
    if args.boots and args.test:
        parser.error("firmware boots need a kernel at -O0 or -O2")
    with TemporaryDirectory(dir=ROOT / "build") as directory:
        if args.setup:
            import setup_image
            setup_image.build(Path(directory), args.level, args.boots, args.kvm)
        elif args.test:
            exercise(Path(directory), args.test)
        else:
            build(Path(directory), args.level, args.boots, args.kvm)
