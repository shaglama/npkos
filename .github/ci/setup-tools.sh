#!/usr/bin/env bash
# Install what a hosted Ubuntu 24.04 runner lacks, then build the pinned Nitpick tools.
# NPKOS_CI_SKIP_APT=1 skips the installation, to try the rest on another machine.
#
# LLVM's packages are checked against .github/ci/pins.env. NASM, QEMU,
# mtools, OVMF, genisoimage and the GRUB builder's libraries come from Ubuntu.
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/common.sh

mkdir -p .tools/debs
packages=()
while IFS=: read -r package hash; do
    file="${package}_${LLVM_DEB_VER}_amd64.deb"
    if [[ ! -f .tools/debs/$file ]]; then
        curl -fsSL --retry 4 --connect-timeout 20 -o ".tools/debs/$file.part" "$LLVM_POOL/$file"
        mv ".tools/debs/$file.part" ".tools/debs/$file"
    fi
    verify ".tools/debs/$file" "$hash"
    packages+=("$PWD/.tools/debs/$file")
done <<< "$LLVM_DEBS"

if [[ ${NPKOS_CI_SKIP_APT:-0} != 1 ]]; then
    [[ ${RUNNER_ENVIRONMENT:-} == github-hosted ]] || die "outside of CI, set NPKOS_CI_SKIP_APT=1"
    sudo apt-get update -qq
    tools=(binutils nasm qemu-system-x86 mtools ovmf genisoimage
           libdevmapper1.02.1 libefiboot1t64 libefivar1t64 liblzma5)
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
        "${tools[@]}" "${packages[@]}" > /dev/null
    dpkg-query -W "${tools[@]}"
fi
scripts/toolchain.sh
scripts/acpi-bios.sh
scripts/loader-tools.sh bios
scripts/loader-tools.sh efi
