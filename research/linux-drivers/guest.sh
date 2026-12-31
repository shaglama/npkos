#!/usr/bin/env bash
# Runs driver-test.c in a virtual machine with an emulated IOMMU and one emulated device.
#
#   guest.sh PARTS nvme|ahci|xhci|igb|e1000e|usb-disk|usb-net [LEVEL=8] [TRACE] [NATIVE]
#
# The first five hand over a PCI device. With the last two the guest keeps its USB controller and
# hands over only the stick or the network adapter.
#
# PARTS is a folder with
#   drv, native   driver-test.c, built in the two ways that its first lines say
#   busybox       linked statically
#   vmlinuz       a Linux kernel with VT-d
#   modules/      its irqbypass, iommufd, vfio, vfio_iommu_type1, vfio-pci-core and vfio-pci, and for
#                 NATIVE the devices' own drivers and what those need; all as .ko
#   strace        only for TRACE, with lib/ and lib64/ if it needs shared libraries
# LEVEL=8 shows Linux's messages, TRACE lists the system calls, NATIVE uses the guest's own driver.
# LIMIT is the time limit in seconds.
set -euo pipefail

here=$(dirname "$(readlink -f "$0")"); parts=$(readlink -f "$1"); device=$2; shift 2
work=$(mktemp -d); trap 'rm -r "$work"' EXIT

mkdir -p "$work/root/bin"
cp "$parts/drv" "$parts/native" "$work/root/"
cp "$parts/busybox" "$work/root/bin/"; ln -s busybox "$work/root/bin/sh"
cp -r "$parts/modules" "$work/root/"
install -m 755 "$here/guest-init" "$work/root/init"
if [ -e "$parts/strace" ]; then cp "$parts/strace" "$work/root/bin/"; fi
for folder in lib lib64; do if [ -e "$parts/$folder" ]; then cp -r "$parts/$folder" "$work/root/"; fi; done
(cd "$work/root" && find . | cpio -o -H newc --quiet) > "$work/root.cpio"

# 64 MiB that are the same on every run. The program adds up every 4096th byte.
python3 -c 'import random, sys; sys.stdout.buffer.write(random.Random(1).randbytes(64 << 20))' > "$work/disk"
python3 -c 'import sys; print("expected checksum", sum(open(sys.argv[1], "rb").read()[::4096]))' "$work/disk"

drive=(-drive "file=$work/disk,format=raw,if=none,id=d")
net=(-netdev "user,id=n,guestfwd=tcp:10.0.2.100:7-cmd:cat")
address=00:03.0
case $device in
    nvme)   mode=disk; with=("${drive[@]}" -device nvme,drive=d,serial=npkos,addr=3) ;;
    ahci)   mode=disk; with=("${drive[@]}" -device ich9-ahci,id=h,addr=3 -device ide-hd,drive=d,bus=h.0) ;;
    xhci)   mode=disk; with=("${drive[@]}" -device qemu-xhci,id=x,addr=3 -device usb-storage,bus=x.0,drive=d) ;;
    igb | e1000e) mode=net; with=("${net[@]}" -device "$device,netdev=n,addr=3") ;;
    usb-disk) mode=disk; address=usb; with=("${drive[@]}" -device qemu-xhci,id=x -device usb-storage,bus=x.0,drive=d) ;;
    usb-net)  mode=net; address=usb; with=("${net[@]}" -device qemu-xhci,id=x -device usb-net,bus=x.0,netdev=n) ;;
    *) echo "no device $device" >&2; exit 2 ;;
esac

timeout "${LIMIT:-60}" qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m 1G \
    -machine q35,kernel-irqchip=split -device intel-iommu,intremap=on,caching-mode=on \
    -nodefaults -display none -serial stdio -no-reboot \
    -kernel "$parts/vmlinuz" -initrd "$work/root.cpio" \
    -append "console=ttyS0 quiet loglevel=3 intel_iommu=on iommu=nopt $* dev=$address,$mode" "${with[@]}"
