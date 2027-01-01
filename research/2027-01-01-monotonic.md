# One second on the boot processor

On 2027-01-01 a KVM guest with an Intel Xeon Gold 6146 at 3.20 GHz hosted
QEMU 8.2.2. The Q35 guests had one processor and 128 MiB each. These
were all the samples in the run. The [test kernel](../tests/kernel/clock_test.npk)
checked the selected source before sending the first marker.

| Processor | Reference | Build | Host interval in ns | Difference in ns |
| :--- | :--- | :--- | ---: | ---: |
| TCG max | PIT | O0 | 1,000,576,356 | +576,356 |
| TCG max | PIT | O2 | 1,000,096,032 | +96,032 |
| TCG qemu64 | PIT | O0 | 1,000,012,928 | +12,928 |
| TCG qemu64 | PIT | O2 | 1,000,142,635 | +142,635 |
| KVM host | KVM, PIT off | O0 | 999,918,270 | −81,730 |
| KVM host | KVM, PIT off | O2 | 1,000,204,303 | +204,303 |
| KVM host | PIT, KVM clock masked | O0 | 1,000,388,091 | +388,091 |
| KVM host | PIT, KVM clock masked | O2 | 1,000,081,692 | +81,692 |

The guest sends `A`, samples its clock, adds one billion nanoseconds and
sends `B` on reaching that deadline. The [host](../scripts/clock-second.py)
calls `time.monotonic_ns()` immediately after reading each byte. Each
difference includes any change in serial delivery and scheduling delay.
All eight absolute differences were below one millisecond (0.1%).
Run this by hand with the host otherwise idle. The last command below
also supplied the startup example in the README.

```sh
source build/ci-qemu/env
scripts/build.sh -O0 tests/kernel/clock_test.npk
scripts/build.sh -O2 tests/kernel/clock_test.npk
scripts/clock-second.py --kvm
scripts/run.sh hello
```

## Publication and failure

A million reads in the main loop span 32 interrupts. Each handler reads
the clock and writes a journal record before the regular PIC acknowledgement.
The test requires all 32 stamps to be ordered and inside the measured interval.
The earlier calibration record retains its original interrupt count.

The [host model](../tests/host/monotonic_test.npk) pauses one reader before
publication and lets a newer sample cross bit 63. Replacing the exchange
with a store failed case 1. Accepting an unchanged timestamp as progress
failed case 2. Both faults failed at both levels and were removed. The model
also covers a sample before the origin, a regression above the origin,
saturation, recovery on the last permitted attempt and a fractional rebase.

```sh
scripts/host-test.sh
scripts/boot-test.py --cpu max 'monotonic time' 'npkos starts'
scripts/boot-test.py --cpu qemu64 'monotonic time' 'npkos starts'
scripts/boot-test.py --kvm --repeat 3 'monotonic time' 'KVM clock' 'npkos starts'
```
