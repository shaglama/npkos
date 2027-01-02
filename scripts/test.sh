#!/usr/bin/env bash
# Everything that must pass before a change is merged. CI runs exactly this.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
source scripts/assemble.sh

roots=(src/npkos.npk)
for root in tests/kernel/*.npk; do
    [[ $root == tests/kernel/check.npk ]] || roots+=("$root")
done

echo "[1/7] Rules of the repository, and the plan"
scripts/check-repo.py
scripts/roadmap.py
scripts/layout.py --check
scripts/abi.py --check
scripts/test-plant.py
scripts/test-loader.py
scripts/test-firmware-map.py

echo "[2/7] Pinned tools"
for tool in nasm qemu-system-x86_64 genisoimage; do
    command -v "$tool" > /dev/null || die "need $tool"
    "$tool" --version 2> /dev/null | head -n 1 || true
done
scripts/toolchain.sh
export NPKOS_TOOLS_VERIFIED=1

echo "[3/7] Compiler acceptance and refusal"
scripts/test-failsafe.py
scripts/compile-test.py

echo "[4/7] Kernels at -O0 and -O2"
jobs=()
for root in "${roots[@]}"; do
    for level in O0 O2; do
        scripts/build.sh "-$level" "$root" & jobs+=($!)
    done
done
failed=0
for job in "${jobs[@]}"; do wait "$job" || failed=1; done
[[ $failed == 0 ]] || die "a kernel could not be built"
scripts/test-stack-sizes.py
LLVM_BIN="$LLVM_BIN" scripts/stack-sizes.py
# A variable wide divide can introduce a compiler runtime dependency (N27).
for object in build/{O0,O2}/scale_test.o; do
    undefined=$("$LLVM_BIN/llvm-nm" --undefined-only --just-symbol-name "$object")
    if grep -E '^__(u?div(mod)?|u?mod|mul|ashl|ashr|lshr)ti[34]$' <<<"$undefined"; then
        die "$object needs a wide arithmetic helper"
    fi
done
scripts/check-heap.py "$LLVM_BIN/llvm-dis" build/{O0,O2}/heap_test.bc
scripts/check-holds.py build/{O0,O2}/{hold_test,lock_test,page_test,ref_test,reserve_test,sleep_lock_test}.ll
scripts/check-pages.py "$LLVM_BIN/llvm-dis" build/O2/page_test.opt.bc
scripts/check-once.py "$LLVM_BIN/llvm-dis" build/O2/once_test.opt.bc build/{O0,O2}/once_test.ll
scripts/check-kvm.py "$LLVM_BIN/llvm-dis" build/O2/clock_test.opt.bc
scripts/check-registers.py "$LLVM_BIN/llvm-objdump" build/O2/machine.elf
scripts/check-flush.py "$LLVM_BIN/llvm-objdump" build/{O0,O2}/flush_test.elf
scripts/check-pat.py "$LLVM_BIN/llvm-objdump" build/{O0,O2}/{npkos,pat_test}.elf

echo "[5/7] The same images from NASM and LLD"
for root in "${roots[@]}"; do
    for level in O0 O2; do
        out="build/$level/$(basename "$root" .npk)"
        assemble_kernel nasm "$root" "$out.reference"
        # -O0, because LLD otherwise orders merged constants by their hashes.
        "$LLVM_BIN/ld.lld" -O0 -T "$floor/kernel.ld" -o "$out.reference.elf" \
            "${objects[@]}" "$out.o" "$out.symbols.o"
        scripts/compare-images.py "$out.elf" "$out.reference.elf"
    done
done

echo "[6/7] Host tests at -O0 and -O2"
scripts/host-test.sh
for level in O0 O2; do
    images=()
    for root in "${roots[@]}"; do images+=("build/$level/$(basename "$root" .npk).elf"); done
    scripts/check-placement.py "build/host/placement_test.$level" --images "${images[@]}"
    scripts/check-kernel-image.py "build/host/kernel_image_test.$level" --images "${images[@]}"
done

echo "[7/7] Boots in QEMU"
for level in O0 O2; do
    LLVM_BIN="$LLVM_BIN" scripts/make-image.py "-$level" --setup --boot
    LLVM_BIN="$LLVM_BIN" scripts/make-image.py "-$level" --boot
done
for cpu in max qemu64; do
    echo "CPU $cpu"
    scripts/boot-test.py --cpu "$cpu"
done
# Check both the requested and the live EFER bits before any feature diagnostic.
scripts/boot-test.py --cpu qemu64,-nx selectors
scripts/boot-test.py --cpu qemu64,-syscall selectors
