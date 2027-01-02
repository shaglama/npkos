# One interrupt at a deadline

The [Intel SDM, volume 3A, sections 13.5.4 and 13.5.4.1](https://cdrdv2-public.intel.com/874249/253668-090-sdm-vol-3a.pdf)
describes the countdown, divider and TSC deadline modes. A zero initial
count or deadline disarms the timer. A vector already pending can still arrive.

The [local timer](../src/nucleus/apic_timer.npk) uses vector `0xf1`.
It reads back the mode and mask before accepting an arm. For the deadline
MSR it sets LVT bits 18 and 17 to `10`. With xAPIC an MFENCE orders the
register page write before WRMSR. Both builds retain this order. With
x2APIC the two writes use MSRs. Without TSC deadline support the masked
countdown runs at divide by 16. Two clock samples bracket each count read.
Setup allows three attempts, each with at most two million polls. It rejects
brackets over 50 µs and observation intervals outside 10 to 50 ms.

## Delivery

The [probe](../src/nucleus/apic_probe.npk) queues an overdue target and
rearms in its handler. It also waits with IF clear for the timer bit in IRR,
then cancels or replaces the request. For replacement it stops the hardware
after setting a target one hour away. After the old interrupt, the new
hardware arm must be visible again. A countdown must read back the full
32-bit initial count. This simulates the end of a chunk without an hour-long
wait. There is no scheduler handoff in this test.

Temporarily returning zero for a due target made the host test exit with 4
at both levels. Writing zero at the hardware boundary made the overdue
test fail for both cases and both builds under TCG and KVM. Both changes
were removed.

## Timing

On 2027-01-01 the host was itself a 16-vCPU KVM guest on an Intel Xeon
Gold 6146 at 3.20 GHz running other work. QEMU 8.2.2 used Q35, one vCPU
and 128 MiB. The [manual check](../scripts/timer-latency.py) runs the
optimized kernel. It verifies the mode, repeats seed 324 independently
and checks 1,000 requests from 10 µs to 10 ms per mode. Each row below
reports the maximum lateness in ns and the number at or above 100,000 ns.
Neither run qualified as an idle-host pass.

| CPU 10 | Countdown maximum | Misses | TSC deadline maximum | Misses |
| :--- | ---: | ---: | ---: | ---: |
| x2APIC | 155,945 | 1 | 64,616 | 0 |
| xAPIC | 57,352 | 0 | 351,008 | 1 |

Each request took exactly one interrupt. None expired early. The timestamp
is the handler's clock sample after EOI. The last guest poll preceded the
late samples by 519,668 ns (request 877) and 374,485 ns (request 957).
These gaps include the time to enter the handler. They cannot establish
the cause of the delay. The script rejects missing, extra, early and late
deliveries. It saves the serial stream under `build/`, with delay, target,
expiry, interrupt count and last poll in each sample. Times are in ns.

Earlier measurements varied with placement. The first unpinned trial
recorded 7 countdown misses and 12 deadline misses. With `taskset -c 1`
there was one miss in each mode. With CPU 13 and the clock probe in
the polling loop the maxima were 2,529,884 and 1,481,587 ns with 4 and
3 misses. [M3.40](../roadmap/steps/03-threads-and-time.md#m340-hand-the-scheduler-tick-to-the-local-timer)
still requires the full bound on idle KVM.

```sh
source build/ci-qemu/env
scripts/build.sh -O0 tests/kernel/apic_test.npk
scripts/build.sh -O2 tests/kernel/apic_test.npk
scripts/host-test.sh
scripts/boot-test.py 'local APIC'
scripts/boot-test.py --kvm 'local APIC'
scripts/boot-test.py --kvm --cpu host,-x2apic 'local APIC timer'
taskset -c 10 scripts/timer-latency.py
taskset -c 10 scripts/timer-latency.py --classic
```

The timer guests run serially in the boot harness because they measure
the PIT when no other reference is available. One startup smoke test
under load rejected all ten PIT batches as unstable. The same image
passed 24 starts with `scripts/boot-test.py --repeat 3 'npkos starts'`.
The stability tolerance and retry limit are unchanged.

## Slow reads during calibration

On 2027-01-01, on the same shared 16-vCPU Xeon Gold 6146 guest with
QEMU 8.2.2 and LLVM 20.1.8, `scripts/test.sh` at the placement change
in [#105](https://github.com/shaglama/npkos/pull/105) failed both
unoptimized `qemu64` delivery tests at the initial mode check. The
APIC binaries matched those from #104. Both failures occurred before
the first deadline. A separate diagnostic build recorded the reason
for each calibration refusal. In nine of sixteen unoptimized countdown
boots with a temporary harness (`python3 build/m1225/compare.py`),
the clock and controller were ready, but the clock readings around
the final count were over 50 µs apart in all three attempts.
The other seven boots passed setup. The original mode check alone
cannot identify which step failed.

[M3.41](../roadmap/steps/03-threads-and-time.md#m341-resample-a-delayed-apic-counter-read)
uses the same [sampling loop](../src/formats/one_shot.npk) on the host
and in the driver. For a delayed read it discards both timestamps and
the count. It can take up to eight readings per endpoint while the
masked timer runs. An invalid clock, a backwards timestamp or zero
count still ends the attempt. The observation must span 10 to 50 ms
between accepted midpoints, with a lower count at the end.

```sh
source build/ci-qemu/env
source build/acpi/noble/env
scripts/build.sh -O0 tests/kernel/apic_test.npk
scripts/build.sh -O2 tests/kernel/apic_test.npk
scripts/plant.py count-width
scripts/plant.py count-retry
scripts/boot-test.py --kvm 'local APIC timer'
scripts/boot-test.py --kvm --cpu host,-x2apic 'local APIC timer'
scripts/boot-test.py --cpu qemu64 -O0 --repeat 8 'local APIC timer countdown'
/usr/lib/llvm-20/bin/llvm-objdump -d --disassemble-symbols=npk.one_shot.count_point build/O2/apic_test.elf
```

The [host test](../tests/host/one_shot_test.npk) rejected a planted
50,001 ns cutoff at both optimization levels with status 11. Limiting
the loop to one read restored the previous refusal and gave status 15
at both levels. Both sets of six KVM boots and all eight countdown
repeats passed. In the optimized loop the load at offset `0x390` or the read of MSR `0x839`
stays between calls to the monotonic clock. A wide interval branches
back to the first call with a decremented budget. These results concern
setup. The idle KVM delivery check remains open in M3.40.
