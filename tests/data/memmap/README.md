# Firmware memory maps from Linux

A capture records what a running Linux exposes under `/sys/firmware/memmap`. Each row keeps the index, start, **inclusive** end and type in that order. The [host test](../../host/firmware_map_test.npk) runs the same [resolver](../../../src/formats/memory_map.npk) as the kernel. Its free bytes describe the firmware map before npkos adds its own reservations or address ceiling.

## Capture on a computer

Copy [firmware_map.py](../../../scripts/firmware_map.py) to a Linux machine with Python 3.7 or later. Run it as an ordinary user. Choose a short model name or nickname without a serial number. On a known physical machine, for example, run

```sh
python3 firmware_map.py --machine 'lab desktop' --environment physical > desktop.toml
```

Use `--environment virtual` in a guest. The default is `unverified`. The person collecting the map supplies this information. A label alone cannot establish that a computer is physical. The script includes the date, kernel release and architecture. It leaves out host names, hardware identifiers, command lines and logs. Review the file before sharing it. Record any metadata redactions in `redactions` and leave all rows intact.

The collector requires one to 2,048 consecutive indices starting at zero. It compares two complete reads and checks the index set again. This catches observed changes without assuming that sysfs provides an atomic snapshot. Keep a capture only on exit status zero. If the directory is absent, a boot log or `/proc/iomem` cannot replace it.

## Replay in npkos

Build both host programs, then supply any extra capture with `--capture`. The tests run offline.

```sh
scripts/host-test.sh -O0 tests/host/firmware_map_test.npk
scripts/host-test.sh -O2 tests/host/firmware_map_test.npk
scripts/check-firmware-map.py --capture desktop.toml build/host/firmware_map_test.O{0,2}
```

Every `.toml` file here runs in CI in original and reverse row order. Before adding a file, check the source, date, machine, environment and redactions. The SHA-256 covers the rows as compact JSON in index order. It catches accidental edits. Review provenance separately and count each physical computer only once toward [M12.1](../../../roadmap/steps/12-native-drivers.md#m121-started-by-the-firmware).

## Virtual control

On 2027-01-02 I ran the following commands in a 16-vCPU Intel Xeon Gold 6146 KVM guest with Linux 7.0.0-56-generic, Python 3.14.4, LLVM 20.1.8 and npkc `2ab8d2c4`. The [capture](kvm.toml) keeps all 15 rows. Both programs found 15 regions and six runs covering 34,288,828,416 bytes before reservations.

```sh
scripts/firmware_map.py --machine 'KVM guest, 16 vCPUs, Intel Xeon Gold 6146' \
    --environment virtual > build/kvm.toml
scripts/check-firmware-map.py --capture build/kvm.toml build/host/firmware_map_test.O{0,2}
```

This control contributes zero physical computers.
