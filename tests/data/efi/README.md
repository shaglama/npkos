# OVMF memory maps

These are the two successful reports from [the EFI probe](../../../research/efi.py) on 2027-01-01 using Ubuntu QEMU 8.2.2 and OVMF 2025.11-3ubuntu7.4. Both Q35 guests used TCG, `-cpu max` and 128 MiB on a 16-vCPU Intel Xeon Gold 6146 KVM guest running Linux 7.0.0-56-generic. The [experiment](../../../research/2027-01-01-firmware.md) gives the tool versions and setup.

Each file is a complete report in hex. The first line holds eight little-endian 64-bit words. Each remaining line holds one 48-byte descriptor, including its padding. In [unchanged](unchanged.hex) the first key worked. In [changed](changed.hex) allocating a loader page forced another call to `GetMemoryMap`. The test reserves that page when computing free runs.

Run the committed cases from the repository root without firmware installed.

```sh
scripts/host-test.sh -O0 tests/host/efi_map_test.npk
scripts/host-test.sh -O2 tests/host/efi_map_test.npk
```

To include fresh reports, run these commands on a host with the probe's dependencies.

```sh
research/efi.py
scripts/check-efi-map.py --overlaps 1000 \
    --capture build/efi-unchanged.bin --capture build/efi-changed.bin \
    build/host/efi_map_test.O0 build/host/efi_map_test.O2
```

The [checker](../../../scripts/check-efi-map.py) reads each report independently, then repeats it with 40-, 48- and 64-byte descriptors. It compares every translated row, every attribute word and the resolver's free runs. Firmware can choose different addresses and map keys on another boot. The command above also extends the 32 seeded overlap cases in CI to 1,000.
