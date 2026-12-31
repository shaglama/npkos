#!/usr/bin/env bash
# Build one kernel image: scripts/build.sh -O0|-O2 ROOT.npk
# The result is build/O0/NAME.elf or build/O2/NAME.elf.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
if [[ $# == 0 ]]; then set -- -O2 src/npkos.npk; fi
[[ $# == 2 && $1 =~ ^-O[02]$ && $2 == *.npk ]] || die "usage: scripts/build.sh -O0|-O2 ROOT.npk"
[[ -n ${NPKOS_TOOLS_VERIFIED:-} ]] || scripts/toolchain.sh

floor=src/floor/x86_64
out="build/${1#-}/$(basename "$2" .npk)"
mkdir -p "$(dirname "$out")"
rm -f "$out.elf"

# What boot.asm calls, and what LLVM may call by name. Everything else is private to the
# image, so that LLVM can drop and inline it.
entries=floor_start,floor_panic,floor_stack_exhausted,memcpy,memmove,memset,memcmp

.tools/npk/npkc "$2" --extra-picky=no-wildx -o "$out.ll"
"$LLVM_BIN/llvm-link" "$out.ll" "$floor/floor.ll" -o "$out.bc"
# Interrupts use the stack below the pointer, so no function may keep data there.
"$LLVM_BIN/opt" -passes="internalize,forceattrs,default<${1#-}>,globaldce" \
    -internalize-public-api-list="$entries" -force-attribute=noredzone "$out.bc" -o "$out.opt.bc"
# The kernel leaves the vector registers to user programs.
"$LLVM_BIN/llc" "$1" -filetype=asm -relocation-model=static -code-model=kernel \
    -mattr=-mmx,-sse,-sse2,-x87,+soft-float "$out.opt.bc" -o "$out.linux.s"
# LLVM compares the stack pointer with the limit word at %fs:0x70, where a Linux program
# has it. The kernel has it in the per-CPU block, at %gs:0x70. No other %fs may be left.
sed -E 's/^(\tcmpq\t)%fs(:112, %r(sp|11))$/\1%gs\2/' "$out.linux.s" > "$out.s"
if grep -n '%fs' "$out.s"; then die "the compiler used %fs in a way that build.sh does not know"; fi
"$LLVM_BIN/llvm-mc" -triple=x86_64-unknown-linux-gnu -filetype=obj "$out.s" -o "$out.o"

.tools/bin/npkasm -f elf64 "$floor/boot.asm" -o "$out.boot.o"
.tools/bin/npkld -T "$floor/kernel.ld" -o "$out.elf" "$out.boot.o" "$out.o"
printf "\x91" | dd of="$out.elf" bs=1 seek=$((0x10a7)) conv=notrunc status=none
echo "Built $out.elf"
