#!/usr/bin/env bash
# Run ordinary Nitpick programs against the compiler's Linux runtime.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
[[ -n ${NPKOS_TOOLS_VERIFIED:-} ]] || scripts/toolchain.sh

shopt -s globstar nullglob
roots=(tests/host/**/*.npk)
levels=(O0 O2)
if (( $# )); then
    [[ $# == 2 && $1 =~ ^-O[02]$ && $2 =~ ^tests/host/[a-z0-9_]+\.npk$ && -f $2 ]] ||
        die "usage: scripts/host-test.sh [-O0|-O2 tests/host/NAME.npk]"
    roots=("$2")
    levels=("${1#-}")
fi
[[ ${#roots[@]} != 0 ]] || die "no host tests"
for root in "${roots[@]}"; do
    name=${root#tests/host/}
    out="build/host/${name%.npk}"
    mkdir -p "$(dirname "$out")"
    scripts/failsafe.py --build "$out.ll" "$root"
    expected=$(sed -n 's|^// \(heap: .*\)$|\1|p' "$root")
    for level in "${levels[@]}"; do
        test_program="$out.$level"
        "$LLVM_BIN/opt" "-$level" "$out.ll" -o "$test_program.bc"
        "$LLVM_BIN/llc" "-$level" -filetype=obj -relocation-model=static \
            "$test_program.bc" -o "$test_program.o"
        "$LLVM_BIN/ld.lld" -static "$test_program.o" .tools/npk/npkrt.o -o "$test_program"
        if [[ $root == tests/host/clock.npk ]]; then
            scripts/clock-oracle.py "$test_program"
        elif [[ $root == tests/host/calendar.npk ]]; then
            scripts/calendar-oracle.py "$test_program"
        elif [[ $root == tests/host/placement_test.npk ]]; then
            scripts/check-placement.py "$test_program"
        elif [[ $root == tests/host/kernel_image_test.npk ]]; then
            scripts/check-kernel-image.py "$test_program"
        elif [[ $root == tests/host/boot_params_test.npk ]]; then
            scripts/check-boot-params.py "$test_program"
        elif [[ $root == tests/host/pe_test.npk ]]; then
            LLVM_BIN="$LLVM_BIN" scripts/make-image.py --test "$test_program"
        elif [[ $root == tests/host/efi_options_test.npk ]]; then
            python3 scripts/efi_options.py "$test_program"
        elif [[ $root == tests/host/efi_tables_test.npk ]]; then
            python3 scripts/efi_tables.py "$test_program"
        elif [[ $root == tests/host/efi_initrd_test.npk ]]; then
            python3 scripts/efi_initrd.py "$test_program"
        elif [[ $root == tests/host/efi_boot_test.npk ]]; then
            python3 scripts/efi_boot.py "$test_program"
        elif [[ $root == tests/host/firmware_map_test.npk ]]; then
            scripts/check-firmware-map.py "$test_program"
        elif [[ $root == tests/host/efi_map_test.npk ]]; then
            scripts/check-efi-map.py "$test_program"
        elif [[ $root == tests/host/elf_test.npk ]]; then
            scripts/make-elf.py "$test_program"
        elif [[ $root == tests/host/usb_test.npk ]]; then
            scripts/check-usb.py "$test_program"
        elif [[ $root == tests/host/usb_pipe_test.npk ]]; then
            scripts/check-usb-pipes.py "$test_program"
        elif [[ $root == tests/host/usb_bind_test.npk ]]; then
            scripts/check-usb-bind.py "$test_program"
        elif [[ $root == tests/host/usb_string_test.npk ]]; then
            scripts/check-usb-strings.py "$test_program"
        elif [[ $root == tests/host/hid_test.npk ]]; then
            scripts/check-hid.py "$test_program"
        elif [[ $root == tests/host/hid_report_test.npk ]]; then
            scripts/check-hid-reports.py "$test_program"
        elif [[ $root == tests/host/script_test.npk ]]; then
            scripts/make-scripts.py "$test_program"
        elif [[ -n $expected ]]; then
            # The pinned runtime writes its allocation totals to stderr at exit.
            NPK_HEAP_STATS=1 timeout 30 "$test_program" 2>"$test_program.heap" || {
                status=$?
                cat "$test_program.heap" >&2
                die "$root at -$level failed with status $status"
            }
            actual=$(<"$test_program.heap")
            [[ $actual == "$expected" ]] || die "$root at -$level expected $expected, got $actual"
        else
            timeout 30 "$test_program" || die "$root at -$level failed with status $?"
        fi
        echo "ok  $level  $root"
    done
done
