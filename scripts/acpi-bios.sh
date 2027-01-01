#!/usr/bin/env bash
# SeaBIOS 1.16.3 builds fallback tables even with Q35's ACPI disabled.
# Return the verified 1.17.0 ROM for the absent-directory test and probe.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

mkdir -p .tools/bin
exec 9> .tools/lock
flock 9
rom="$PWD/.tools/bin/seabios-$SEABIOS_ROM_SHA256.bin"
if [[ ! -f $rom ]]; then
    work=$(mktemp -d "$PWD/.tools/bios.XXXXXXXX")
    trap 'rm -rf "$work"' EXIT
    system=/usr/share/seabios/bios-256k.bin
    if [[ -f $system && $(sha256sum "$system" | cut -d' ' -f1) == "$SEABIOS_ROM_SHA256" ]]; then
        cp "$system" "$work/bios.bin"
    else
        curl -fsSL --retry 4 --connect-timeout 20 -o "$work/seabios.deb" "$SEABIOS_DEB"
        verify "$work/seabios.deb" "$SEABIOS_DEB_SHA256"
        dpkg-deb --fsys-tarfile "$work/seabios.deb" |
            tar -xOf - ./usr/share/seabios/bios-256k.bin > "$work/bios.bin"
    fi
    verify "$work/bios.bin" "$SEABIOS_ROM_SHA256"
    mv "$work/bios.bin" "$rom"
fi
verify "$rom" "$SEABIOS_ROM_SHA256"
printf '%s\n' "$rom"
