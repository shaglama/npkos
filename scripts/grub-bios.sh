#!/usr/bin/env bash
# Cache only the packages. Unpack a fresh matched pair for each setup test.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

if [[ $# != 0 ]]; then
    [[ $# == 1 && $1 == "$PWD"/build/* && $(realpath -m -- "$1") == "$1" ]] ||
        die "expected an absolute path under build"
fi
mkdir -p .tools/debs
exec 9> .tools/lock
flock 9

package() {
    local file="${1}_${GRUB_VERSION}_amd64.deb" hash=$2
    local path=".tools/debs/$file"
    if [[ ! -f $path ]]; then
        curl -fsSL --retry 4 --connect-timeout 20 -o "$path.part" "$GRUB_POOL/$file"
        verify "$path.part" "$hash"
        mv "$path.part" "$path"
    fi
    verify "$path" "$hash"
    archives+=("$path")
}

archives=()
package grub-common "$GRUB_COMMON_SHA256"
package grub-pc-bin "$GRUB_PC_SHA256"
if [[ $# == 1 ]]; then
    mkdir "$1"
    for deb in "${archives[@]}"; do
        dpkg-deb -x "$deb" "$1"
    done
fi
