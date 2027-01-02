"""Boot a disk sector under SeaBIOS and check the real-mode setup handoff."""

from mmap import ACCESS_READ, mmap
from struct import pack, unpack_from
import subprocess

from setup_boot import MODULE, entry, report
from setup_image import BASE, PAGE, ROOT, binary

SETUP = 0x50000
PARAMS = SETUP + PAGE
COMMAND = b"npkos=real caf\xc3\xa9"
SMAP = 0x534d4150
TOKEN = 0xf0010001


def row(before, after, start=0, length=64 << 20, kind=1, size=20, flags=1, signature=SMAP):
    return pack("<IIIIQQII", before, after, signature, size, start, length, kind, flags)


def cases():
    yield "SeaBIOS", [], True
    first = row(0, TOKEN)
    last = row(TOKEN, 0, 0x600000, PAGE, 2, 24)
    yield "final reservation", [first, last], True
    yield "carry", [first, row(TOKEN, 0, signature=0)], False
    yield "bad signature", [first, row(TOKEN, 0, signature=SMAP ^ 1)], False
    for length in (19, 21, 25, 0x10014):
        yield f"reply size {length}", [first, row(TOKEN, 0, size=length)], False
    yield "zero length", [first, row(TOKEN, 0, length=0)], False
    yield "wrapped end", [first, row(TOKEN, 0, (1 << 64) - PAGE, PAGE + 1)], False
    yield "invalid attributes", [first, row(TOKEN, 0, size=24, flags=0)], False
    yield "repeated token", [first, row(TOKEN, 1), row(1, TOKEN)], False
    full = [row(i, i + 1) for i in range(127)]
    yield "128 entries", full + [row(127, 0, 0x600000, PAGE, 2)], True
    yield "too many entries", full + [row(127, 128)], False


def trials():
    for name, rows, valid in cases():
        yield name, rows, valid, 0
    for mode, name in enumerate(("short heap", "command overlap", "initramfs overlap"), 1):
        yield name, [], False, mode


def inspect(ram, image, memory, module, output, rows):
    count = ram[PARAMS + 0x1e8]
    runs = report(ram, output, image, PARAMS, COMMAND, module)
    if not 1 <= count <= 128:
        raise SystemExit("invalid E820 count")
    if not rows:
        if not runs or not any(start <= 0x600000 < start + size for start, size in runs):
            raise SystemExit("no usable SeaBIOS memory at 6 MiB")
        return
    end = BASE + memory
    expected = [(end, 0x600000), (0x601000, MODULE & -PAGE),
                ((MODULE + len(module) + PAGE - 1) & -PAGE, 64 << 20)]
    if count == len(rows) - 1 and any(p <= 0x600000 < p + n for p, n in runs):
        raise SystemExit("final E820 page incorrectly left free")
    descriptors = b"".join(r[16:36] for r in rows)
    if (count != len(rows) or ram[PARAMS + 0x2d0:PARAMS + 0x2d0 + len(descriptors)] != descriptors
            or runs != [(p, q - p) for p, q in expected]):
        raise SystemExit(f"wrong real-mode E820 map with {count} entries and runs {runs}")


def bios_scratch(ram, page, data):
    # real.asm builds the zero page one page above its own code. Check
    # the completed count and final BIOS reply left in its workspace.
    setup = page - PAGE
    count = ram[page + 0x1e8]
    last = page + 0x2d0 + 20 * (count - 1)
    return (0x10000 <= setup <= 0x90000 and 1 <= count <= 128
            and ram[setup + 0x268:setup + 0x278] == data[0x268:0x278]
            and unpack_from("<H", ram, setup + 0x818)[0] == count
            and ram[setup + 0x800:setup + 0x814] == ram[last:last + 20])


def direct(folder, args, image, memory, module, data):
    # Let QEMU choose both the setup segment and the module location.
    (folder / "ram").unlink(missing_ok=True)
    guest = subprocess.run(args + ["-kernel", "bzImage", "-append", COMMAND.decode(),
                                   "-initrd", "module"],
                           cwd=folder, stdout=subprocess.PIPE, timeout=30)
    if guest.returncode != 1:
        raise SystemExit(f"QEMU loader exit {guest.returncode}, {guest.stdout[-300:]!r}")
    with (folder / "ram").open("rb") as file, mmap(file.fileno(), 0, access=ACCESS_READ) as ram:
        page = entry(ram, image, 32)
        if not 0x11000 <= page <= 0x91000 or not bios_scratch(ram, page, data):
            raise SystemExit("missing real-mode zero page from QEMU")
        address, = unpack_from("<I", ram, page + 0x218)
        runs = report(ram, guest.stdout, image, page, COMMAND, module, address)
        if (address < BASE + memory or not runs
                or any(p < address + len(module) and address < p + n for p, n in runs)):
            raise SystemExit("QEMU initramfs outside high memory or left free")
    print("ok  setup16  QEMU -kernel")


def bios_args(kvm, bios=None):
    if bios is None:
        bios = subprocess.check_output([ROOT / "scripts/acpi-bios.sh"], text=True).strip()
    return [
        "qemu-system-x86_64", "-nodefaults", "-no-user-config", "-no-reboot",
        "-display", "none", "-serial", "stdio", "-bios", bios, "-debugcon", "file:screen",
        "-device", "isa-debug-exit,iobase=0x501,iosize=4",
        "-machine", "q35,memory-backend=mem",
        "-m", "128M", "-object", "memory-backend-file,id=mem,size=128M,share=on,mem-path=ram",
        "-accel", "kvm" if kvm else "tcg", "-cpu", "host" if kvm else "max",
    ]


def verify_real(folder, image, memory, module, kvm):
    sector = binary(folder, "tests/boot/setup/disk.asm", f"-DMODULE_BYTES={len(module)}")
    data = (folder / "bzImage").read_bytes()
    start = (data[0x1f1] + 1) * 512
    inputs = data[:start].ljust(0x8000, b"\xa5") + COMMAND + b"\0"
    (folder / "payload").write_bytes(data[start:])
    direct_args = bios_args(kvm)
    args = direct_args + ["-drive", "if=ide,format=raw,file=disk"]
    for name, at in (("payload", BASE), ("module", MODULE)):
        args += ["-device", f"loader,file={name},addr={at},force-raw=on"]
    for case, rows, valid, mode in trials():
        stop = 6 + 40 * len(rows)
        replies = pack("<BBHH", bool(rows), mode, 6, stop) + b"".join(rows)
        disk = sector + inputs.ljust(65 * 512, b"\0") + replies
        (folder / "disk").write_bytes(disk.ljust(1 << 20, b"\0"))
        (folder / "ram").unlink(missing_ok=True)
        guest = subprocess.run(args, cwd=folder, stdout=subprocess.PIPE, timeout=30)
        screen = (folder / "screen").read_bytes()
        with (folder / "ram").open("rb") as file, mmap(file.fileno(), 0, access=ACCESS_READ) as ram:
            if (guest.returncode != (1 if valid else 9)
                    or unpack_from("<H", ram, 0x60002)[0] != stop
                    or ram[SETUP:SETUP + 0x1f1] != data[:0x1f1]
                    or ram[0x7c00:0x7e00] != sector):
                raise SystemExit(f"setup16 {case} exit {guest.returncode}, {guest.stdout[-300:]!r}")
            if mode:
                if (ram[SETUP + start:SETUP + 0x4000] != inputs[start:0x4000]
                        or guest.stdout or screen != b"npkos: invalid setup space\r\n"):
                    raise SystemExit(f"touched ungranted space or wrong refusal for {case}")
            elif ram[SETUP + 0x4000:SETUP + 0x8000] != inputs[0x4000:0x8000]:
                raise SystemExit(f"setup exceeded its stack in {case}")
            elif valid:
                entry(ram, image, 32)
                inspect(ram, image, memory, module, guest.stdout, rows)
            elif (ram[PARAMS + 0x1e8] or guest.stdout
                  or screen != b"npkos: unsupported BIOS memory map\r\n"):
                raise SystemExit(f"wrong setup16 refusal for {case}, {screen!r}")
        print(f"ok  setup16  {case}")
    direct(folder, direct_args, image, memory, module, data)
