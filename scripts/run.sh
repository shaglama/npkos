#!/usr/bin/env bash
# Build the kernel and boot it in QEMU with the serial port on this terminal:
#
#   scripts/run.sh [COMMAND LINE FOR THE KERNEL]
#
# Press Ctrl-A, then X to leave QEMU while the kernel is running.
set -euo pipefail
cd "$(dirname "$0")/.."
scripts/build.sh -O2 src/npkos.npk
status=0
qemu-system-x86_64 -nodefaults -no-user-config -machine q35 -cpu max -m 128M -display none \
    -serial mon:stdio -no-reboot -device isa-debug-exit,iobase=0x501,iosize=4 \
    -kernel build/O2/npkos.elf -append "$*" || status=$?
# The exit device makes an odd status of the kernel's own.
[[ $((status % 2)) == 1 ]] || { echo "QEMU ended with status $status" >&2; exit 1; }
exit $((status >> 1))
