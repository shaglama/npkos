# Source from bash at the repository root.
source .github/ci/pins.env
LLVM_BIN=${LLVM_BIN:-/usr/lib/llvm-20/bin}
die() { echo "npkos: $*" >&2; exit 1; }
verify() {
    local found
    found=$(sha256sum "$1" | cut -d' ' -f1)
    [[ $found == "$2" ]] || die "wrong SHA-256 for $1 (found $found, expected $2)"
}

# Select exactly the requested functions on every link. The cache can also
# contain files from other branches or earlier versions of the runtime.
read_strings() {
    local name
    local -A seen=()
    text_objects=()
    mapfile -t text_names < src/floor/strings.txt
    for name in "${text_names[@]}"; do
        [[ $name =~ ^npk_[a-z_]+$ ]] || die "invalid text function: $name"
        [[ -n ${TEXT_SHA256[$name]:-} ]] || die "no pinned SHA-256 for $name"
        [[ ! -v seen[$name] ]] || die "duplicate text function: $name"
        seen[$name]=1
        text_objects+=(".tools/npk/$name-${TEXT_SHA256[$name]}.bc")
    done
}
