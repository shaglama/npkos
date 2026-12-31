#!/usr/bin/env bash
# Everything that must pass before a change is merged. CI runs exactly this.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
source scripts/assemble.sh

roots=(src/npkos.npk tests/kernel/*.npk)

echo "[1/5] Rules of the repository, and the plan"
scripts/check-repo.py
scripts/roadmap.py
scripts/layout.py --check

echo "[2/5] Pinned tools"
for tool in nasm qemu-system-x86_64; do
    command -v "$tool" > /dev/null || die "need $tool"
    "$tool" --version 2> /dev/null | head -n 1 || true
done
scripts/toolchain.sh
export NPKOS_TOOLS_VERIFIED=1

echo "[3/5] Kernels at -O0 and -O2"
jobs=()
for root in "${roots[@]}"; do
    for level in O0 O2; do
        scripts/build.sh "-$level" "$root" & jobs+=($!)
    done
done
failed=0
for job in "${jobs[@]}"; do wait "$job" || failed=1; done
[[ $failed == 0 ]] || die "a kernel could not be built"

echo "[4/5] The same images from NASM and LLD"
for root in "${roots[@]}"; do
    for level in O0 O2; do
        out="build/$level/$(basename "$root" .npk)"
        assemble_kernel nasm "$root" "$out.reference"
        # -O0, because LLD otherwise orders merged constants by their hashes.
        "$LLVM_BIN/ld.lld" -O0 -T "$floor/kernel.ld" -o "$out.reference.elf" \
            "${objects[@]}" "$out.o"
        scripts/compare-images.py "$out.elf" "$out.reference.elf"
    done
done

echo "[5/5] Boots in QEMU"
scripts/boot-test.py
