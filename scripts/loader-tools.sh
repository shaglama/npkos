#!/usr/bin/env bash
# Cache only the packages. Unpack fresh tools for each boot manager test.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

[[ ${1:-} == bios || ${1:-} == efi ]] || die "expected bios or efi"
mode=$1
shift
if [[ $# != 0 ]]; then
    [[ $# == 1 && $1 == "$PWD"/build/* && $(realpath -m -- "$1") == "$1" ]] ||
        die "expected an absolute path under build"
fi
mkdir -p .tools/debs
exec 9> .tools/lock
flock 9

package() {
    local path=".tools/debs/${1##*/}" hash=$2
    if [[ ! -f $path ]]; then
        curl -fsSL --retry 4 --connect-timeout 20 -o "$path.part" "$LOADER_POOL/$1"
        verify "$path.part" "$hash"
        mv "$path.part" "$path"
    fi
    verify "$path" "$hash"
    archives+=("$path")
}

archives=()
package "main/g/grub2/grub-common_${GRUB_VERSION}_amd64.deb" "$GRUB_COMMON_SHA256"
if [[ $mode == bios ]]; then
    package "main/g/grub2/grub-pc-bin_${GRUB_VERSION}_amd64.deb" "$GRUB_PC_SHA256"
else
    package "main/g/grub2-unsigned/grub-efi-amd64-bin_${GRUB_VERSION}_amd64.deb" "$GRUB_EFI_SHA256"
    package "$SYSTEMD_BOOT_DEB" "$SYSTEMD_BOOT_SHA256"
    package "$OVMF_DEB" "$OVMF_DEB_SHA256"
fi
if [[ $# == 1 ]]; then
    mkdir "$1"
    for deb in "${archives[@]}"; do
        dpkg-deb -x "$deb" "$1"
    done
fi
