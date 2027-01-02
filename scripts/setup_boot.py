"""Boot the raw file with Q35 test firmware, then inspect physical RAM."""

from mmap import ACCESS_READ, mmap
import re
from struct import unpack_from
import subprocess

from efi_initrd import archive
from setup_image import BASE, LINK, PAGE, PREFIX, binary

LINE = 0x800ff8
MODULE = 0x901fff
HIGH = 1 << 32
RECORD_BYTES = 248


def boot_stage(image):
    return image.names["kernel_state"] - LINK + BASE + 5 * 8 + 1024 * 256


def entry(ram, image, mode):
    bits = ram[image.names["setup_bits"] - LINK + BASE]
    if bits != mode:
        raise SystemExit(f"expected setup{mode}, observed setup{bits}")
    return unpack_from("<Q", ram, image.names["setup_source"] - LINK + BASE)[0]


def inspect(ram, output, image, memory, mode, command, module):
    page = 0x8000 if mode == 32 else HIGH
    end = BASE + memory
    if unpack_from("<I", ram, 0x7010)[0] & 0x200:
        raise SystemExit("setup loader left interrupts enabled")
    if ram[end - 1] != 0 or ram[end:end + PAGE] != b"\xa5" * PAGE:
        raise SystemExit("wrong extent of setup zero fill")
    if mode == 64:
        # Before CR3 changes, only the entry has to execute and the BSS
        # must be cleared. Other file pages can remain untouched.
        for p in range(BASE, end, PAGE):
            word, = unpack_from("<Q", ram, 0x15000 + (p // PAGE) * 8)
            dirty = p >= image.names["bss_start"] - LINK + BASE
            if (word & ~0x60 != p | 3 or (p == BASE and not word & 0x20)
                    or (dirty and word & 0x60 != 0x60)):
                raise SystemExit(f"wrong setup identity mapping {p:#x} ({word:#x})")
        if unpack_from("<Q", ram, 0x15000 + (end // PAGE) * 8)[0]:
            raise SystemExit("loader mapped beyond init_size")
    runs = report(ram, output, image, page, command, module)
    expected = [(end + PAGE, 0x600000), (0x601000, 0x700000), (0x702000, LINE & -PAGE),
                ((LINE + len(command) + PAGE) & -PAGE, MODULE & -PAGE),
                ((MODULE + len(module) + PAGE - 1) & -PAGE, 64 << 20)]
    if runs != [(p, q - p) for p, q in expected]:
        raise SystemExit(f"wrong setup free ranges {runs!r}")


def report(ram, output, image, page, command, module, address=MODULE):
    source = image.names["setup_source"] - LINK + BASE
    stage = boot_stage(image)
    record = stage + 8
    mods = record + RECORD_BYTES + 1024 * 24
    if (unpack_from("<Q", ram, source)[0] != page or ram[record] != 2
            or unpack_from("<Q", ram, stage)[0] != 2
            or unpack_from("<QQ", ram, record + 40) != (page, PAGE)
            or unpack_from("<QQ", ram, mods) != (address, len(module))
            or ram[address:address + len(module)] != module):
        raise SystemExit("wrong setup source, record or module")
    lines = output.replace(b"\r", b"").splitlines()
    for marker in (b"npkos: Nitpick on the bare machine", b'command line: "' + command + b'"'):
        if sum(line.endswith(b"] " + marker) for line in lines) != 1:
            raise SystemExit(f"missing setup message {marker!r}")
    runs = re.findall(rb"\] memory free (0x[0-9a-f]+) \+(0x[0-9a-f]+)\r?\n", output)
    return [(int(p, 16), int(n, 16)) for p, n in runs]


def protected_args(folder, mode, cycle, command, module, kvm):
    (folder / "line").write_bytes(command + b"\0")
    rom = binary(folder, "tests/boot/setup/loader.asm", f"-DMODE={mode}",
                 f"-DMODULE_BYTES={len(module)}", f"-DCYCLE={int(cycle)}")
    (folder / "rom").write_bytes(rom)
    args = [
        "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-no-reboot",
        "-display", "none", "-serial", "stdio", "-bios", "rom",
        "-device", "isa-debug-exit,iobase=0x501,iosize=4",
        "-machine", "q35,max-ram-below-4g=128M,memory-backend=mem",
        "-m", "130M", "-object", "memory-backend-file,id=mem,size=130M,share=on,mem-path=ram",
        "-accel", "kvm" if kvm else "tcg", "-cpu", "host" if kvm else "max",
    ]
    for name, at in (("bzImage", 16 << 20), ("module", MODULE), ("line", LINE)):
        args += ["-device", f"loader,file={name},addr={at},force-raw=on"]
    return args


def verify(folder, image, memory, kvm):
    module = archive()
    (folder / "module").write_bytes(module)
    for mode, cycle in ((32, False), (64, False), (32, True)):
        command = f"npkos=setup{mode} café".encode()
        args = protected_args(folder, mode, cycle, command, module, kvm)
        (folder / "ram").unlink(missing_ok=True)
        guest = subprocess.run(args, cwd=folder, stdout=subprocess.PIPE, timeout=30)
        with (folder / "ram").open("rb") as file, mmap(file.fileno(), 0, access=ACCESS_READ) as ram:
            if mode == 64:
                target, = unpack_from("<Q", ram, 0x7000)
                if guest.returncode == 7 and target == BASE - PREFIX + 0x200:
                    raise SystemExit("64-bit setup offset counted from the file")
                if target != BASE + image.names["setup64"] - LINK:
                    raise SystemExit(f"wrong 64-bit setup target {target:#x}")
            entry(ram, image, mode)
            if cycle and guest.returncode == 5 and guest.stdout == b"npkos: invalid setup record\r\n":
                print("ok  setup32  cyclic setup chain refused")
                continue
            if cycle or guest.returncode != 1:
                raise SystemExit(f"setup{mode} exit {guest.returncode}, {guest.stdout[-600:]!r}")
            inspect(ram, guest.stdout, image, memory, mode, command, module)
        print(f"ok  setup{mode}  command, module, zero page and memory extents")
    return module
