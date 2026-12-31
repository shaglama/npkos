#!/usr/bin/env bash
# Build the tools that npkos is built with, from the commits in .github/ci/pins.env:
#
#   .tools/npk/npkc     the Nitpick compiler, which its own seed builds
#   .tools/bin/npkasm   the assembler
#   .tools/bin/npkld    the linker
#
# Tools that are already there are only verified. Nothing outside .tools/ is written.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

for tool in llc opt llvm-link llvm-mc llvm-nm llvm-objcopy llvm-objdump ld.lld; do
    [[ -x $LLVM_BIN/$tool ]] || die "need LLVM $LLVM_VERSION; set LLVM_BIN to the directory with $tool"
    version=$("$LLVM_BIN/$tool" --version)
    [[ $version == *" $LLVM_VERSION"* ]] || die "need $tool $LLVM_VERSION, found $version"
done

root=$PWD
mkdir -p .tools/npk .tools/bin
exec 9> .tools/lock
flock 9
work=$(mktemp -d "$root/.tools/work.XXXXXXXX")
trap 'rm -rf "$work"' EXIT

checkout() { # checkout DIRECTORY REPOSITORY COMMIT
    git init -q "$1"
    git -C "$1" fetch -q --depth 1 "$2" "$3"
    git -C "$1" checkout -q --detach FETCH_HEAD
    [[ $(git -C "$1" rev-parse HEAD) == "$3" ]] || die "$2 gave another commit than $3"
}

verify_compiler() {
    verify "$1/npkc.ll" "$NITPICK_IR_SHA256"
    verify "$1/npkrt.o" "$NPKRT_O_SHA256"
    verify "$1/npkc" "$NPKC_SHA256"
}

# The steps of section 3 of the compiler's INSTALL.md.
build_compiler() (
    cd "$work/nitpick"
    assemble=("$LLVM_BIN/llc" -O0 -filetype=obj -relocation-model=static)
    link=("$LLVM_BIN/ld.lld" -static)
    mkdir out
    "${assemble[@]}" runtime/npkrt.ll -o out/npkrt.o
    "${assemble[@]}" bootstrap/seed/stage1.ll -o seed.o
    "${link[@]}" -o seed seed.o out/npkrt.o
    ulimit -Sn 1024
    ./seed src/npkc.npk -o out/npkc.ll
    "${assemble[@]}" out/npkc.ll -o npkc.o
    "${link[@]}" -o out/npkc npkc.o out/npkrt.o
    verify_compiler out
    mv out/npkrt.o out/npkc.ll out/npkc "$root/.tools/npk/"
)

# npkasm and npkld expect the compiler's library in .nitpick/lib of their checkout. The
# names of the files on the way end up in the program, and so in its hash.
build_tool() ( # build_tool NAME REPOSITORY COMMIT SHA256
    checkout "$work/$1" "$2" "$3"
    ln -s "$work/nitpick" "$work/$1/.nitpick"
    cd "$work/$1"
    "$root/.tools/npk/npkc" "src/$1.npk" --extra-picky=no-wildx -o "$1.ll"
    "$LLVM_BIN/opt" -O2 -S "$1.ll" -o "$1.opt.ll"
    "$LLVM_BIN/llc" -O2 -filetype=obj -relocation-model=static "$1.opt.ll" -o "$1.o"
    "$LLVM_BIN/ld.lld" -static -o "$1" "$1.o" "$root/.tools/npk/npkrt.o"
    verify "$1" "$4"
    mv "$1" "$root/.tools/bin/"
)

# A pin that changed makes the tool wrong, so it is built again.
current() { [[ -f $1 && $(sha256sum "$1" | cut -d' ' -f1) == "$2" ]]; }
missing=()
current .tools/npk/npkc "$NPKC_SHA256" && current .tools/npk/npkc.ll "$NITPICK_IR_SHA256" &&
    current .tools/npk/npkrt.o "$NPKRT_O_SHA256" || missing+=(npkc)
current .tools/bin/npkasm "$NPKASM_SHA256" || missing+=(npkasm)
current .tools/bin/npkld "$NPKLD_SHA256" || missing+=(npkld)

if [[ ${#missing[@]} != 0 ]]; then
    echo "Building ${missing[*]}; this takes a few minutes, once"
    checkout "$work/nitpick" "$NITPICK_REPO" "$NITPICK_COMMIT"
    jobs=()
    for tool in "${missing[@]}"; do
        case $tool in
            npkc) build_compiler ;;
            npkasm) build_tool npkasm "$NPKASM_REPO" "$NPKASM_COMMIT" "$NPKASM_SHA256" & jobs+=($!) ;;
            npkld) build_tool npkld "$NPKLD_REPO" "$NPKLD_COMMIT" "$NPKLD_SHA256" & jobs+=($!) ;;
        esac
    done
    failed=0
    for job in "${jobs[@]}"; do wait "$job" || failed=1; done
    [[ $failed == 0 ]] || die "a tool could not be built"
fi
verify_compiler .tools/npk
verify .tools/bin/npkasm "$NPKASM_SHA256"
verify .tools/bin/npkld "$NPKLD_SHA256"
echo "Verified npkc ${NITPICK_COMMIT::8}, npkasm ${NPKASM_COMMIT::8}, npkld ${NPKLD_COMMIT::8} and LLVM $LLVM_VERSION"
