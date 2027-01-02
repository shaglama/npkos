"""Compare the two GRUB BIOS handoffs to the same checked setup file."""

from mmap import ACCESS_READ, mmap
from struct import unpack_from
import subprocess

from setup_boot import RECORD_BYTES, boot_stage, entry, report
from setup_image import BASE, LINK, PAGE, PREFIX, ROOT, binary
from setup_real import bios_args, bios_scratch

COMMAND = b"BOOT_IMAGE=/bzimage npkos=grub"
MENU = ROOT / "tests/boot/loaders/grub-bios.cfg"


def media(folder, real, request, options="npkos=grub"):
    kernel, archive = ("linux16", "initrd16") if real else ("linux", "initrd")
    menu = MENU.read_text().format(request=request, kernel=kernel, archive=archive, options=options)
    (folder / "menu.cfg").write_text(menu)
    modules = f"biosdisk iso9660 serial terminal search search_fs_file {kernel} normal halt echo"
    grub = folder / "grub/usr"
    subprocess.run([grub / "bin/grub-mkstandalone", "-d", grub / "lib/grub/i386-pc",
                    "-O", "i386-pc-eltorito", "--install-modules=" + modules,
                    "--modules=" + modules, "--locales=", "--fonts=", "--themes=",
                    "-o", "iso/grub.img", "boot/grub/grub.cfg=menu.cfg"], cwd=folder, check=True)
    subprocess.run(["genisoimage", "-quiet", "-R", "-o", "boot.iso", "-b", "grub.img",
                    "-no-emul-boot", "-boot-load-size", "4", "-boot-info-table", "iso"],
                   cwd=folder, check=True)


def published(ram, image, memory, source, rows, line, address, module, output):
    runs = report(ram, output, image, source, COMMAND, module, address)
    record = boot_stage(image) + 8
    if (unpack_from("<3Q", ram, record + 16) != (len(rows), 1, 0)
            or unpack_from("<3Q", ram, record + 88) != (line, len(COMMAND) + 1, len(COMMAND))):
        raise SystemExit("wrong GRUB map count, module count or command span")
    for i, row in enumerate(rows):
        if unpack_from("<QQI", ram, record + RECORD_BYTES + i * 24) != row:
            raise SystemExit(f"wrong GRUB memory row {i}")

    # On this Q35, all usable bytes above 1 MiB form one interval.
    # Account for every page of the kernel and both ends of the archive.
    high = [(p, p + n) for p, n, kind in rows if kind == 1 and p + n > BASE]
    if len(high) != 1 or high[0][0] != BASE or high[0][1] > len(ram):
        raise SystemExit(f"unexpected Q35 high RAM {high}")
    stop = high[0][1]
    if any(kind != 1 and p < stop and p + n > BASE for p, n, kind in rows):
        raise SystemExit("unexpected Q35 high RAM reservation")
    spans = [(BASE + memory, address & -PAGE),
             ((address + len(module) + PAGE - 1) & -PAGE, stop & -PAGE)]
    if (address + len(module) > stop or not runs
            or runs != [(p, end - p) for p, end in spans if end > p]):
        raise SystemExit(f"wrong free pages after GRUB initramfs {runs}")


def inspect(ram, image, memory, data, module, guest, request, replay):
    source = entry(ram, image, 32)
    if not PAGE <= source <= BASE - PAGE:
        raise SystemExit(f"unexpected GRUB zero page at {source:#x}")
    page = ram[source:source + PAGE]
    saved = image.names["setup_page"] - LINK + BASE
    if (page != ram[saved:saved + PAGE] or page[0x202:0x208] != b"HdrS\x0c\x02"
            or page[0x210] != 0x72 or any(page[0x250:0x258])):
        raise SystemExit("wrong GRUB header or saved zero page")
    count = page[0x1e8]
    if not 1 <= count <= 128:
        raise SystemExit("invalid GRUB E820 count")
    rows = [unpack_from("<QQI", page, 0x2d0 + 20 * i) for i in range(count)]

    if bios_scratch(ram, source, data) != (request == "linux16"):
        raise SystemExit(f"GRUB {request} used the wrong setup entry")

    line, = unpack_from("<I", page, 0x228)
    address, size = unpack_from("<II", page, 0x218)
    command = COMMAND + b"\0"
    if (not 0 < line <= BASE - len(command) or ram[line:line + len(command)] != command
            or ram[saved + PAGE:saved + PAGE + len(command)] != command
            or address < BASE + memory or size != len(module) or ram[address:address + size] != module):
        raise SystemExit("wrong GRUB command, initramfs address or contents")
    output = guest.stdout.replace(b"\r", b"")
    if replay is None:
        marker = f"npkos test {request}\n".encode()
        if output.count(marker) != 1 or data[0x1fe:0x200] != b"\x55\xaa":
            raise SystemExit("missing GRUB menu marker or file signature")
        output = output.partition(marker)[2]
    elif (source, page) != replay:
        raise SystemExit("test ROM changed the supplied GRUB page")
    signature = page[0x1fe:0x200]
    if request in ("linux16", "control"):
        if signature != b"\x55\xaa" or guest.returncode != 1:
            raise SystemExit(f"{request} boot failed {guest.returncode}, {output[-240:]!r}")
        published(ram, image, memory, source, rows, line, address, module, output)
    else:
        # This GRUB leaves boot_flag zero on the direct path. A different
        # refusal or a successful return must trigger a fresh investigation.
        stage = boot_stage(image)
        if (signature != b"\0\0" or guest.returncode != 5
                or output != b"npkos: invalid setup record\n"
                or unpack_from("<Q", ram, stage)[0] != 1
                or any(ram[stage + 8:stage + 8 + RECORD_BYTES])):
            raise SystemExit(f"unexpected GRUB direct handoff {guest.returncode}, {output[-240:]!r}")
    return rows, source, page


def verify_grub(folder, image, memory, module, kvm):
    subprocess.run([ROOT / "scripts/loader-tools.sh", "bios", folder / "grub"], check=True)
    data = (folder / "bzImage").read_bytes()

    def run(args, request, replay=None):
        (folder / "ram").unlink(missing_ok=True)
        guest = subprocess.run(args, cwd=folder, stdout=subprocess.PIPE, timeout=30)
        with (folder / "ram").open("rb") as file, mmap(file.fileno(), 0, access=ACCESS_READ) as ram:
            return inspect(ram, image, memory, data, module, guest, request, replay)

    iso = folder / "iso"
    iso.mkdir()
    (iso / "bzimage").write_bytes(data)
    (iso / "initramfs").write_bytes(module)
    args = bios_args(kvm) + ["-cdrom", "boot.iso", "-boot", "order=d,strict=on"]
    media(folder, True, "linux16")
    bios_rows, _, _ = run(args, "linux16")
    print("ok  GRUB  linux16 and initrd16, BIOS map and free pages")
    media(folder, False, "linux")
    rows, source, page = run(args, "linux")
    if rows != bios_rows:
        raise SystemExit("GRUB command pairs supplied different memory maps")
    print("ok  GRUB  linux and initrd, zero boot_flag refused at setup32")

    # Two separate ROM boots isolate the signature. The GRUB boots above
    # always use the original media and the unmodified loader handoff.
    line, = unpack_from("<I", page, 0x228)
    address, = unpack_from("<I", page, 0x218)
    rom = binary(folder, "tests/boot/setup/loader.asm", "-DMODE=32", f"-DREPLAY_PAGE={source}")
    (folder / "rom").write_bytes(rom)
    (folder / "payload").write_bytes(data[PREFIX:])
    (folder / "line").write_bytes(COMMAND + b"\0")
    args = bios_args(kvm, "rom")
    for name, at in (("payload", BASE), ("page", source), ("line", line), ("module", address)):
        args += ["-device", f"loader,file={name},addr={at},force-raw=on"]
    (folder / "page").write_bytes(page)
    run(args, "replay", (source, page))
    print("ok  setup32  captured GRUB page refused")
    control = page[:0x1fe] + data[0x1fe:0x200] + page[0x200:]
    (folder / "page").write_bytes(control)
    run(args, "control", (source, control))
    print("ok  setup32  GRUB page with file boot_flag accepted")
