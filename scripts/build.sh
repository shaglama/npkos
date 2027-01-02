#!/usr/bin/env bash
# Build one kernel image: scripts/build.sh -O0|-O2 ROOT.npk
# The result is build/O0/NAME.elf or build/O2/NAME.elf.
# With --efi or --setup also package the kernel as BOOTX64.EFI or bzImage.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
sizes_only=false
package=
if [[ ${1:-} == --stack-only ]]; then sizes_only=true; shift; fi
if [[ ${1:-} =~ ^--(efi|setup)$ && $sizes_only == false ]]; then package=$1; shift; fi
if [[ $# == 0 ]]; then set -- -O2 src/npkos.npk; fi
[[ $# == 2 && $1 =~ ^-O[02]$ && $2 == *.npk ]] ||
    die "usage: scripts/build.sh [--stack-only|--efi|--setup] -O0|-O2 ROOT.npk"
if [[ -n $package ]]; then
    [[ $2 == src/npkos.npk ]] || die "$package requires src/npkos.npk"
    image=BOOTX64.EFI
    if [[ $package == --setup ]]; then image=bzImage; fi
    rm -f "build/${1#-}/$image"
fi
[[ -n ${NPKOS_TOOLS_VERIFIED:-} ]] || scripts/toolchain.sh

source scripts/assemble.sh
out="build/${1#-}/$(basename "$2" .npk)"
mkdir -p "$(dirname "$out")"
rm -f "$out.stack.o"
if ! "$sizes_only"; then rm -f "$out.elf"; fi

# What the assembly calls, and what LLVM may call by name. Everything else is private to the
# image, so that LLVM can drop and inline it.
entries=floor_start,floor_resume,floor_trap,floor_after_interrupt,floor_panic,floor_stack_exhausted,memcpy,memmove,memset,memcmp,bcmp
# npkc omits noinline from IR (N15). Keep token cleanup out of the
# ordinary free path and the guarded stack setup's two page table
# editors out of its callers. The complete bootstrap mapping check also
# needs its own frame. In the test images preserve the two stack sizes,
# the register dump's breakpoint and the trace's three Nitpick callers.
attributes=(-force-attribute=noredzone -force-attribute=npk.tokens.return_token:noinline
    -force-attribute=npk.stacks.enter_stacks:noinline
    -force-attribute=npk.tables.bootstrap_intact:noinline)
case "$2" in
    */loader_test.npk) entries+=,image_delta,moved_root ;;
    */npkos.npk) entries+=,image_delta,moved_root,setup_source ;;
    */lock_test.npk) entries+=,npk.lock_probe.inside,npk.lock_probe.tick,npk_dalloc ;;
    */ref_test.npk) entries+=,npk.ref_probe.inspect ;;
    */reserve_test.npk) entries+=,npk.reserve_probe.inspect ;;
    */lock_lists.npk) entries+=,npk.list_probe.inspect ;;
    */hold_test.npk) entries+=,npk.hold_probe.interrupted ;;
    */heap_test.npk) entries+=,npk_dalloc ;;
    */interrupts.npk) entries+=,npk.interrupts.inspect ;;
    */preempt_test.npk) entries+=,npk.preempt_test.inside,npk.preempt_probe.awaken ;;
    */once_test.npk) entries+=,npk.once_probe.read_pair ;;
    */sleep_lock_test.npk) entries+=,npk.sleep_probe.interrupted ;;
    */wait_test.npk) entries+=,npk.wait_probe.interrupted,npk.wait_race.contend ;;
    */threads_test.npk) entries+=,npk.switch_probe.interrupted ;;
    */thread_stacks.npk) entries+=,npk.thread_stack_probe.inspect ;;
    */stack_areas.npk) entries+=,npk.stack_probe.bounds ;;
    */clock_test.npk) entries+=,npk.clock_test.inside ;;
    */ticks.npk) entries+=,npk.ticks.inside ;;
    */log_test.npk)
        entries+=,kernel_state,npk.log_test.replace,npk.log_test.crash,npk.log_test.tick ;;
    */interrupt_stack.npk)
        entries+=,npk.interrupt_stack.inspect
        attributes+=(-force-attribute=npk.interrupt_stack.twenty:noinline
                     -force-attribute=npk.interrupt_stack.forty:noinline) ;;
    */faults.npk)
        entries+=,npk.exceptions.registers,npk.faults.outer
        for name in exceptions.registers faults.outer faults.middle faults.inner \
                    testing.processor_test; do
            attributes+=("-force-attribute=npk.$name:noinline")
        done ;;
esac

read_strings
scripts/failsafe.py --build "$out.ll" "$2"
"$LLVM_BIN/llvm-link" "$out.ll" "$floor/floor.ll" "$floor/layout.ll" "${text_objects[@]}" -o "$out.bc"
# Merge identical constants here. At -O0 npkld merges them and LLD keeps them (N14).
# Interrupts use the stack below the pointer, so no function may keep data there.
"$LLVM_BIN/opt" -passes="internalize,forceattrs,default<${1#-}>,globaldce,constmerge" \
    -internalize-public-api-list="$entries" "${attributes[@]}" "$out.bc" -o "$out.opt.bc"
# Keep frames for fault reports. Leave the vector registers to user programs.
"$LLVM_BIN/llc" "$1" --stack-size-section --frame-pointer=all -filetype=asm -relocation-model=static -code-model=kernel \
    -mattr=-mmx,-sse,-sse2,-x87,+soft-float "$out.opt.bc" -o "$out.linux.s"
# LLVM compares the stack pointer with the limit word at %fs:0x70, where a Linux program
# has it. The kernel has it in the per-CPU block, at %gs:0x70. No other %fs may be left.
# After a jump table LLVM 20 can associate the frame with .rodata.
# All function labels here are in .text, including those before a table.
sed -E -e 's/^(\tcmpq\t)%fs(:112, %r(sp|11))$/\1%gs\2/' \
       -e 's/^(\s*\.section\s+\.stack_sizes,"o",@progbits,)\.rodata$/\1.text/' \
       "$out.linux.s" > "$out.s"
if grep -n '%fs' "$out.s"; then die "the compiler used %fs in a way that build.sh does not know"; fi
"$LLVM_BIN/llvm-mc" -triple=x86_64-unknown-linux-gnu -filetype=obj "$out.s" -o "$out.stack.o"
if "$sizes_only"; then exit 0; fi
# Keep the measurements and their relocations out of both links.
"$LLVM_BIN/llvm-objcopy" --remove-section=.stack_sizes "$out.stack.o" "$out.o"

assemble_kernel .tools/bin/npkasm "$2" "$out"
export LLVM_BIN
link=(.tools/bin/npkld -T "$floor/kernel.ld" "${objects[@]}" "$out.o")
"${link[@]}" -o "$out.first.elf"
scripts/symbols.py make "$out.first.elf" "$out.symbols.o"
"${link[@]}" "$out.symbols.o" -o "$out.final.elf"
scripts/symbols.py check "$out.first.elf" "$out.final.elf"
mv "$out.final.elf" "$out.elf"
echo "Built $out.elf"
if [[ -n $package ]]; then
    export NPKOS_TOOLS_VERIFIED=1
    scripts/host-test.sh "$1" tests/host/kernel_image_test.npk
    if [[ $package == --setup ]]; then
        scripts/make-image.py "$1" --setup
        exit 0
    fi
    scripts/host-test.sh "$1" tests/host/placement_test.npk
    scripts/host-test.sh "$1" tests/host/pe_test.npk
    scripts/host-test.sh "$1" tests/host/efi_options_test.npk
    scripts/host-test.sh "$1" tests/host/efi_tables_test.npk
    scripts/host-test.sh "$1" tests/host/efi_initrd_test.npk
    scripts/host-test.sh "$1" tests/host/efi_map_test.npk
    scripts/host-test.sh "$1" tests/host/efi_boot_test.npk
    scripts/make-image.py "$1"
fi
