#!/usr/bin/env python3
"""Compare the processor test at both optimization levels with a running Linux guest.

Run scripts/test.sh first. Supply an x86-64 Linux boot image with an initramfs,
proc and the serial console built in, plus a static BusyBox and cpio on the host.
"""

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ("vendor_id", "cpu family", "model", "model name", "stepping", "address sizes", "flags")
FLAGS = set("""
    nx syscall fxsr sse2 cx8 pge pcid invpcid smep smap umip fsgsbase xsave xsaveopt
    xsavec erms fsrm pdpe1gb x2apic tsc_deadline_timer constant_tsc nonstop_tsc rdrand rdseed pat tsc apic
""".split())


def initramfs(folder, busybox):
    root = folder / "root"
    for name in ("bin", "dev", "proc"):
        (root / name).mkdir(parents=True)
    shutil.copy(busybox, root / "bin/busybox")
    (root / "bin/sh").symlink_to("busybox")
    init = root / "init"
    init.write_text("""#!/bin/sh
/bin/busybox mount -t proc proc /proc
/bin/busybox cat /proc/cpuinfo
/bin/busybox poweroff -f
""")
    init.chmod(0o755)
    image = folder / "init.cpio"
    names = b"bin\nbin/busybox\nbin/sh\ndev\nproc\ninit\n"
    with image.open("wb") as output:
        subprocess.run(["cpio", "--quiet", "-o", "-H", "newc"], cwd=root,
                       input=names, stdout=output, check=True)
    return image


def boot(cpu, kernel, archive=None):
    accel = "kvm" if cpu == "host" else "tcg,thread=multi"
    args = ["qemu-system-x86_64", "-nodefaults", "-no-user-config", "-display", "none",
            "-serial", "stdio", "-no-reboot", "-machine", "q35", "-accel", accel,
            "-cpu", cpu, "-smp", "1", "-m", "512M", "-kernel", kernel]
    if archive:
        args.extend(["-initrd", archive, "-append", "console=ttyS0 panic=-1 quiet"])
    else:
        args.extend(["-device", "isa-debug-exit,iobase=0x501,iosize=4", "-append", "cpuinfo"])
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                            timeout=90)
    fields = {}
    for line in result.stdout.splitlines():
        key, _, value = line.partition(":")
        if key.strip() in FIELDS:
            fields[key.strip()] = value.strip()
    if result.returncode != (0 if archive else 1) or fields.keys() != set(FIELDS):
        raise SystemExit(f"{cpu} {kernel} failed ({result.returncode})\n"
                         f"{result.stderr}\n{result.stdout[-2000:]}")
    flags = fields["flags"].split()
    if not archive and len(set(flags)) != len(flags):
        raise SystemExit(f"{cpu} repeated flag in {flags}")
    fields["flags"] = sorted(FLAGS.intersection(flags) if archive else flags)
    return fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("linux", type=Path, help="readable vmlinuz image")
    parser.add_argument("--busybox", type=Path, default=shutil.which("busybox"))
    parser.add_argument("--kvm", action="store_true", help="also compare the host CPU")
    args = parser.parse_args()
    if not args.linux.is_file() or not args.busybox or not args.busybox.is_file():
        parser.error("supply a Linux boot image and a static BusyBox")
    models = ["qemu64", "max"]
    if args.kvm:
        models.append("host")
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as work:
        archive = initramfs(Path(work), args.busybox)
        for cpu in models:
            linux = boot(cpu, args.linux, archive)
            for level in ("O0", "O2"):
                actual = boot(cpu, ROOT / "build" / level / "processor_test.elf")
                for key in FIELDS:
                    if actual[key] != linux[key]:
                        raise SystemExit(f"{cpu} {level} {key}\n"
                                         f"Linux {linux[key]}\nnpkos {actual[key]}")
                print(f"ok  {level}  {cpu}  {linux['model name']}  {len(linux['flags'])} flags")


if __name__ == "__main__":
    main()
