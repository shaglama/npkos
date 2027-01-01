# Measuring the boot processor's counter

On 2027-01-01 an Intel Xeon Gold 6146 at 3.20 GHz running under KVM hosted these guests. The pinned QEMU 8.2.2 ran a Q35 machine with one processor and 128 MiB. Each row is a fresh boot of the [test kernel](../tests/kernel/clock_test.npk) with automatic selection. All six chose counter 2 and reported sampled stability. Each numerator below divided by 59,659 gives the reported rate in Hz. A batch contains three measured intervals.

| CPU | Execution | Build | Numerator | Batches |
| :--- | :--- | :--- | ---: | ---: |
| qemu64 | TCG | O0 | 190458810726836 | 1 |
| qemu64 | TCG | O2 | 190457954022160 | 1 |
| max | TCG | O0 | 190459046976872 | 1 |
| max | TCG | O2 | 190457609192562 | 1 |
| host | KVM | O0 | 190374955089058 | 1 |
| host | KVM | O2 | 190445706008930 | 2 |

Run `scripts/test.sh` to build both images. The first line below selects the local installation of the CI emulator. The debug exit for success gives shell status 1.

```sh
source build/ci-qemu/env
for cpu in qemu64 max host; do
    accel=tcg,thread=multi
    if [[ $cpu == host ]]; then accel=kvm; fi
    for level in O0 O2; do
        echo "$cpu $level"
        qemu-system-x86_64 -nodefaults -no-user-config -display none -serial stdio \
            -no-reboot -machine q35 -accel "$accel" -cpu "$cpu" -smp 1 -m 128M \
            -device isa-debug-exit,iobase=0x501,iosize=4 -kernel "build/$level/clock_test.elf" \
            -append report || test "$?" = 1 || exit 1
    done
done
```

## What the tests establish

The [host model](../tests/host/calibration_test.npk) exercised the direct crystal path, an incomplete leaf, stopped inputs, a backwards sample, median selection, the 0.1% boundary, ten inconsistent batches and contradictory sources. With the iteration check removed, a fixed timestamp and a low input ran into a three-second host timeout at both levels. With the check restored the model returned after exactly four million polls.

The boot tests force the 8254, then ask counter 0 for one interrupt. They also cover a missing timer, a missing frequency leaf with no timer, a masked TSC and an absent TSC. All 100 boots per model passed. The [comparison against a Linux guest](2026-12-31-processor.md) matched at both levels for each CPU, now including `tsc` among the 26 named flags.

```sh
source build/ci-qemu/env
scripts/boot-test.py --cpu qemu64 --repeat 10 'counter calibration'
scripts/boot-test.py --cpu max --repeat 10 'counter calibration'
scripts/boot-test.py --kvm --repeat 10 'counter calibration'
scripts/compare-cpu.py --kvm build/m113/linux-root/boot/vmlinuz-7.0.0-56-generic
```

These rates check consistency within a batch. [M3.39](../roadmap/steps/03-threads-and-time.md#m339-monotonic-time-on-the-boot-processor) will compare a guest second against an independent host clock.

## Scheduling gaps during measurement

On 2027-01-01 on the same shared 16-vCPU host, two runs of the following commands
each stopped after 473 of 474 boots with the `max` CPU. The normal kernel reported
`TSC unstable batches 10 KVM absent or masked`. The first failure was the long
command line at `-O0`. The second was `npkos starts` at `-O2`. Between the two runs
the long command line passed five times with the original image.

```sh
source build/ci-qemu/env
scripts/test.sh
scripts/boot-test.py --cpu max -O0 --repeat 5 'log truncates a long command line'
scripts/test.sh
```

The counter 2 survey in those boots grouped consecutive intervals in threes.
A pause around one edge could spoil the whole batch. The log records the failed
agreement check but does not identify which instruction was delayed.

The [survey](../src/formats/calibration.npk) now records the shortest poll in each
interval. It measures how much longer the final count write took than one such
poll, and how much longer the last low and first high observations together
took than two. Each excess has a floor of zero. This estimates extra delay on
either side of the interval. It cannot bound a systematic bias in every access.

If the sum exceeds a thousandth of the elapsed ticks, the survey spends the
attempt but omits the interval from its batch. It still requires three samples
with a spread within a thousandth of their median. It still takes at most 30
intervals. A missing edge ends the survey immediately.

The [host model](../tests/host/calibration_test.npk) supplies 27 matching but
delayed samples and three clean ones at a different rate. The clean samples
are exactly at the delay limit. With the first of them removed, the survey has
to refuse the other two. Temporarily accepting every sample failed the test at
both optimization levels. Removing the iteration bound separately timed out
on the fixed input after three seconds at each level. Both faults were removed.

On 2027-01-01 on the same host, the following checks passed all 100 boots per
emulated CPU and all 30 KVM boots with the filter in place.

```sh
source build/ci-qemu/env
for level in O0 O2; do
    scripts/build.sh "-$level" src/npkos.npk
    scripts/build.sh "-$level" tests/kernel/clock_test.npk
done
for cpu in max qemu64; do
    scripts/boot-test.py --cpu "$cpu" --repeat 5 'npkos starts' \
        'log truncates a long command line' 'counter calibration'
done
scripts/boot-test.py --kvm --repeat 3 'counter calibration'
```

## References

The [Intel SDM, volume 2](https://cdrdv2-public.intel.com/789581/325383-sdm-vol-2abcd.pdf) gives the ratio and crystal frequency in CPUID leaf 15H and describes ordering for RDTSC. The door fences both sides of RDTSC. Calibration adds serializing CPUID instructions around the read so it can run without assuming a particular vendor's LFENCE configuration.

The [Intel 8254 data sheet, mode 0](https://www.scs.stanford.edu/10wi-cs140/pintos/specs/8254.pdf#page=10) describes the load pulse and the output transition. The [Intel 200 Series PCH data sheet, chapter 12](https://www.intel.co.uk/content/dam/www/public/us/en/documents/datasheets/200-series-chipset-pch-datasheet-vol-1.pdf#page=99) describes the shared command port and counter 2 gate. The measurement brackets the final count write and successive status reads with timestamps. The estimated edge lies midway between the last low and first high observation. Port latency and scheduling can still affect the estimate.
