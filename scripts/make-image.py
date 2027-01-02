#!/usr/bin/env python3
"""Package a checked kernel ELF as an x64 EFI application, or test the PE reader."""

import argparse
import os
from pathlib import Path
from runpy import run_path
from struct import pack, unpack_from
import subprocess
from tempfile import TemporaryDirectory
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


def manager(folder, child, options):
    (folder / "child.efi").write_bytes(child)
    (folder / "options.bin").write_bytes(options)
    images = []
    for tool in (ROOT / ".tools/bin/npkasm", "nasm"):
        subprocess.run([tool, "-fwin64", ROOT / "tests/boot/efi/parent.asm", "-o", "parent.obj"],
                       cwd=folder, check=True)
        images.append(link(folder, "manager", ["parent.obj"]))
    if images[0] != images[1]:
        raise SystemExit("npkasm and NASM produced different EFI test managers")
    _, at, length, rva = sections(images[0])[b".data"]
    if (rva != 0x2000 or length != 8 + len(options)
            or images[0][at + 8:at + length] != options):
        raise SystemExit("wrong location for the test manager's writable options")
    return images[0]


def assemble(folder, kernel, probe=False):
    if not 64 <= len(kernel) <= LIMIT:
        raise PayloadSizeError("EFI payload must occupy 64 bytes through 8 MiB")
    (folder / "payload.elf").write_bytes(kernel)
    images = []
    for tool in (ROOT / ".tools/bin/npkasm", "nasm"):
        objects = []
        sources = [ROOT / "src/floor/x86_64/efi/start.asm"]
        if probe:
            sources.append(ROOT / "tests/boot/efi/return.asm")
        for source in sources:
            obj = source.stem + ".obj"
            subprocess.run([tool, "-fwin64", f"-DPAYLOAD_CRC={crc32(kernel)}", source,
                            "-o", obj], cwd=folder, check=True)
            objects.append(obj)
        # In the ordinary application the first and only code contribution
        # is .text in start.obj. Get its length independently of the PE header.
        with (folder / objects[0]).open("rb") as source:
            name, code = unpack_from("<8s8xI", source.read(40), 20)
        if name.rstrip(b"\0") != b".text":
            raise SystemExit("missing .text at the start of the Win64 section table")
        entry = "probe" if probe else "efi_main"
        images.append((link(folder, entry, objects), code))
    if images[0] != images[1]:
        raise SystemExit("npkasm and NASM produced different EFI images")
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


def build(folder, level, boot):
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
    image, code = assemble(folder, kernel)
    check(host / ("pe_test." + level), packet(image, kernel, code, True), "kernel application")
    if boot:
        from efi import verify, verify_options
        probe, _ = assemble(folder, kernel, probe=True)
        tables = host / ("efi_tables_test." + level)
        verify(image, sections(image), probe, sections(probe), tables)
        verify_options(host / ("efi_options_test." + level),
                       lambda options: manager(folder, probe, options), tables)
    (folder / "BOOTX64.EFI").write_bytes(image)
    (folder / "BOOTX64.EFI").replace(output)
    print(f"Built {output.relative_to(ROOT)} with {len(kernel)} kernel bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--test", type=Path, metavar="PE_TEST")
    for level in ("O0", "O2"):
        mode.add_argument("-" + level, dest="level", action="store_const", const=level)
    parser.add_argument("--boot", action="store_true", help="run the OVMF fallback and return tests")
    args = parser.parse_args()
    if args.boot and args.test:
        parser.error("--boot needs a kernel at -O0 or -O2")
    with TemporaryDirectory(dir=ROOT / "build") as directory:
        if args.test:
            exercise(Path(directory), args.test)
        else:
            build(Path(directory), args.level, args.boot)
