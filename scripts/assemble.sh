# Both linkers must take the same objects in the same order, including a test's own
# assembly when it has any. The caller supplies the assembler, root module and output stem.
floor=src/floor/x86_64
assemble_kernel() {
    local LC_ALL=C assembler=$1 stem=$3 root source object
    root=$(realpath --relative-to=. -- "$2")
    local sources=("$floor"/*.asm)
    if [[ $root == tests/kernel/* && -f ${root%.npk}.asm ]]; then
        sources+=("${root%.npk}.asm")
    fi
    objects=()
    for source in "${sources[@]}"; do
        object="$stem.asm${#objects[@]}.o"
        "$assembler" -f elf64 -I"$floor/" "$source" -o "$object"
        objects+=("$object")
    done
}
