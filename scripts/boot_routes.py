"""Boot one checked ELF as PVH and as a flat setup image with the EFI test inputs."""

from mmap import ACCESS_READ, mmap
from struct import pack
import subprocess

import boot_compare
import setup_boot
import setup_grub
import setup_image
import setup_real
from setup_image import BASE, PREFIX, ROOT, binary


def compare(folder, snapshot, text, archive, kvm):
    image, memory, data = setup_image.package(folder, snapshot)
    (folder / "module").write_bytes(archive)
    bios = setup_real.bios_args(kvm)
    loader = ["-append", text, "-initrd", "module"]

    def run(label, args, command=text):
        (folder / "ram").unlink(missing_ok=True)
        guest = subprocess.run(args, cwd=folder, stdout=subprocess.PIPE, timeout=30)
        if guest.returncode != 1:
            raise SystemExit(f"{label} exit {guest.returncode}, {guest.stdout[-380:]!r}")
        with (folder / "ram").open("rb") as file, mmap(file.fileno(), 0, access=ACCESS_READ) as ram:
            if label == "PVH":
                inputs = boot_compare.pvh(ram)
            else:
                protected = label in ("setup32", "setup64")
                bits = 64 if label == "setup64" else 32
                page = setup_boot.entry(ram, image, bits)
                if protected:
                    setup_boot.inspect(ram, guest.stdout, image, memory, bits,
                                       command.encode(), archive)
                elif page >= BASE or not setup_real.bios_scratch(ram, page, data):
                    raise SystemExit(f"{label} skipped real mode")
                if label == "setup16" and page != setup_real.PARAMS:
                    raise SystemExit("wrong disk setup page")
                if label == "GRUB BIOS" and guest.stdout.count(b"npkos test linux16") != 1:
                    raise SystemExit("missing GRUB BIOS marker")
                inputs = boot_compare.setup(ram, page, protected)
            result = boot_compare.verify(ram, guest.stdout, image, inputs, command, archive)
        print(f"ok  compare  {label}, {result}")

    run("PVH", bios + ["-kernel", snapshot] + loader)
    for bits in (32, 64):
        args = setup_boot.protected_args(folder, bits, False, text.encode(), archive, kvm)
        run(f"setup{bits}", args)

    # The disk sector loads the real-mode prefix and its command. A zero
    # override flag leaves the firmware's own E820 service in control.
    sector = binary(folder, "tests/boot/setup/disk.asm", f"-DMODULE_BYTES={len(archive)}")
    inputs = data[:PREFIX].ljust(0x8000, b"\xa5") + text.encode() + b"\0"
    disk = sector + inputs.ljust(65 * 512, b"\0") + pack("<BBHH", 0, 0, 6, 6)
    (folder / "disk").write_bytes(disk.ljust(1 << 20, b"\0"))
    (folder / "payload").write_bytes(data[PREFIX:])
    args = bios + ["-drive", "if=ide,format=raw,file=disk"]
    for name, at in (("payload", BASE), ("module", setup_boot.MODULE)):
        args += ["-device", f"loader,file={name},addr={at},force-raw=on"]
    run("setup16", args)
    run("QEMU setup", bios + ["-kernel", "bzImage"] + loader)

    subprocess.run([ROOT / "scripts/loader-tools.sh", "bios", folder / "grub"], check=True)
    iso = folder / "iso"
    iso.mkdir()
    (iso / "bzimage").write_bytes(data)
    (iso / "initramfs").write_bytes(archive)
    # GRUB's linux16 adds the file name and quotes each literal backslash.
    setup_grub.media(folder, True, "linux16", " ".join(f"'{w}'" for w in text.split()))
    expected = "BOOT_IMAGE=/bzimage " + text.replace("\\", "\\\\")
    run("GRUB BIOS", bios + ["-cdrom", "boot.iso", "-boot", "order=d,strict=on"], expected)
