#!/usr/bin/env bash
# Run ordinary Nitpick programs against the compiler's Linux runtime.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
[[ -n ${NPKOS_TOOLS_VERIFIED:-} ]] || scripts/toolchain.sh

shopt -s globstar nullglob
roots=(tests/host/**/*.npk)
[[ ${#roots[@]} != 0 ]] || die "no host tests"
for root in "${roots[@]}"; do
    name=${root#tests/host/}
    out="build/host/${name%.npk}"
    mkdir -p "$(dirname "$out")"
    .tools/npk/npkc "$root" --extra-picky=no-wildx -o "$out.ll"
    for level in O0 O2; do
        test_program="$out.$level"
        "$LLVM_BIN/opt" "-$level" "$out.ll" -o "$test_program.bc"
        "$LLVM_BIN/llc" "-$level" -filetype=obj -relocation-model=static \
            "$test_program.bc" -o "$test_program.o"
        "$LLVM_BIN/ld.lld" -static "$test_program.o" .tools/npk/npkrt.o -o "$test_program"
        timeout 30 "$test_program" || die "$root at -$level failed with status $?"
        echo "ok  $level  $root"
    done
done
