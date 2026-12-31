# Source from bash at the repository root.
source .github/ci/pins.env
LLVM_BIN=${LLVM_BIN:-/usr/lib/llvm-20/bin}
die() { echo "npkos: $*" >&2; exit 1; }
verify() {
    local found
    found=$(sha256sum "$1" | cut -d' ' -f1)
    [[ $found == "$2" ]] || die "wrong SHA-256 for $1 (found $found, expected $2)"
}
