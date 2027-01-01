#!/usr/bin/env bash
# Build the tools that npkos is built with, from the commits in .github/ci/pins.env:
#
#   .tools/npk/npkc     the Nitpick compiler, which its own seed builds
#   .tools/npk/*.bc     individual runtime functions for kernel text
#   .tools/bin/npkasm   the assembler
#   .tools/bin/npkld    the linker
#
# Tools that are already there are only verified. Nothing outside .tools/ is written.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

for tool in llc opt llvm-extract llvm-link llvm-mc llvm-nm llvm-objcopy llvm-objdump llvm-readobj ld.lld; do
    [[ -x $LLVM_BIN/$tool ]] || die "need LLVM $LLVM_VERSION; set LLVM_BIN to the directory with $tool"
    version=$("$LLVM_BIN/$tool" --version)
    [[ "$version " == *" $LLVM_VERSION"[[:space:]]* ]] || die "need $tool $LLVM_VERSION, found $version"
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

# Inspect the isolated function before inlining or dead code elimination.
# A new dependency needs review even on a path the kernel never takes.
verify_text() {
    local file=$1 name=$2 imports symbol
    imports=$("$LLVM_BIN/llvm-nm" --undefined-only --just-symbol-name "$file")
    while IFS= read -r symbol; do
        case $symbol in
            memcpy|npk_alloc_internal|npk_heap_bad|npk_quarantine|'') ;;
            *) die "$name imports unreviewed symbol $symbol" ;;
        esac
    done <<< "$imports"
    verify "$file" "${TEXT_SHA256[$name]}"
}

build_text() (
    # The input path becomes the bitcode's source_filename.
    cd "$work/nitpick"
    for i in "${!text_names[@]}"; do
        name=${text_names[i]}
        "$LLVM_BIN/llvm-extract" --func="$name" runtime/npkrt.ll -o "$name.bc"
        verify_text "$name.bc" "$name"
        mv "$name.bc" "$root/${text_objects[i]}"
    done
)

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
read_strings
for file in "${text_objects[@]}"; do
    if [[ ! -f $file ]]; then missing+=(text); break; fi
done

if [[ ${#missing[@]} != 0 ]]; then
    echo "Building ${missing[*]}; this takes a few minutes, once"
    checkout "$work/nitpick" "$NITPICK_REPO" "$NITPICK_COMMIT"
    jobs=()
    for tool in "${missing[@]}"; do
        case $tool in
            npkc) build_compiler ;;
            npkasm) build_tool npkasm "$NPKASM_REPO" "$NPKASM_COMMIT" "$NPKASM_SHA256" & jobs+=($!) ;;
            npkld) build_tool npkld "$NPKLD_REPO" "$NPKLD_COMMIT" "$NPKLD_SHA256" & jobs+=($!) ;;
            text) build_text ;;
        esac
    done
    failed=0
    for job in "${jobs[@]}"; do wait "$job" || failed=1; done
    [[ $failed == 0 ]] || die "a tool could not be built"
fi
verify_compiler .tools/npk
verify .tools/bin/npkasm "$NPKASM_SHA256"
verify .tools/bin/npkld "$NPKLD_SHA256"
for i in "${!text_names[@]}"; do
    verify_text "${text_objects[i]}" "${text_names[i]}"
done
echo "Verified npkc ${NITPICK_COMMIT::8}, npkasm ${NPKASM_COMMIT::8}, npkld ${NPKLD_COMMIT::8} and LLVM $LLVM_VERSION"
