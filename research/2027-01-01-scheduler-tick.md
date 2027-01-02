# Moving a live turn from IRQ0 to vector 0xf1

The [preemption test](../tests/kernel/preempt_test.npk) installs the clock and starts a group with IF
clear. The [scheduler](../src/nucleus/scheduler_tick.npk) prepares the local controller, including the
countdown measurement if needed, before any worker starts counter zero. The boot CPU owns both
controllers.

## Handoff

The [Intel SDM 3A, sections 13.5 and
13.8](https://cdrdv2-public.intel.com/874249/253668-090-sdm-vol-3a.pdf) describes LINT0 ExtINT. The
PIC supplies the vector and takes the EOI. Only the boot processor receives this input. A local timer
delivery uses its own vector and APIC EOI. Neither handler switches stacks. The optimized preemption
image has two direct calls to `floor_switch`, in `smap_entry.outer` and `npk.switching.change`. The
former runs after the interrupt handler and the latter handles voluntary switches.

The first worker pins itself and starts counter zero in mode 2, divisor 1,193. The [PIC
driver](../src/nucleus/pic.npk) takes the timer claim only after the local timer is prepared and still
disarmed. To return the claim it checks the in-service bit and masks only the timer input. The [8254,
mode 0](https://www.scs.stanford.edu/26sp-cs212/pintos/specs/8254.pdf#page=11) with count one leaves
OUT high at terminal count. An edge can stay latched behind the mask. The [8259A request and service
registers](https://www.scs.stanford.edu/26sp-cs212/pintos/specs/8259A.pdf#page=17) distinguish this
from an accepted request. Only the latter needs an EOI. The test unmasks the cascade with all
secondary lines disabled to check that the other masks survive both transitions.

Each charge starts at the previous sample and ends at the new monotonic reading. The scheduler checks
the queue's expiry decision against the original end of the turn. Losing or counting service twice
would shift that boundary. Handoff of a partial turn arms the original deadline. If a turn is already
pending, the switch on pin release starts the next worker's budget.

The [probe](../src/nucleus/preempt_probe.npk) holds the pin through expiry, disables interrupts and
observes another IRQ0 in the request register. The [assembly check](../tests/kernel/preempt_test.asm)
requires worker two to be current on the first local interrupt. Worker one cannot resume before two
expiries. On the last exit the switch to idle must clear any arm.

Clearing the request immediately after the final charge failed the pinned case at both optimization
levels. Both partial-turn cases passed with that fault. The fault was removed.

## Machine and commands

On 2027-01-01 the host was a 16-vCPU Linux guest on an Intel Xeon Gold 6146 at 3.20 GHz. The QEMU
8.2.2 Q35 guests had one processor and 128 MiB. KVM here runs inside another virtual machine. The host
was shared.

```sh
source build/ci-qemu/env
scripts/build.sh -O0 tests/kernel/preempt_test.npk
scripts/build.sh -O2 tests/kernel/preempt_test.npk
/usr/lib/llvm-20/bin/llvm-objdump -d build/O2/preempt_test.elf |
    awk '/^[0-9a-f]+ <.*>:/ {symbol=$2} /callq.*<floor_switch>/ {print symbol,$1}'
scripts/boot-test.py --cpu qemu64 'scheduler tick'
scripts/boot-test.py 'scheduler tick' 'local APIC timer'
scripts/boot-test.py --kvm 'scheduler tick' 'local APIC timer'
scripts/boot-test.py --kvm --cpu host,-x2apic 'scheduler tick' 'local APIC timer'
```

## Countdown calibration

With `scripts/boot-test.py -O0 --cpu qemu64 --repeat 24 'scheduler tick'` a temporary assertion
located four failures out of 48 boots in countdown setup, before IRQ0 started. A second assertion on
the third attempt caught a counter read bracketed by clock samples more than 50 µs apart during
`--repeat 32`. The diagnostics were removed.

The [driver](../src/nucleus/apic_timer.npk) now permits up to eight brackets at each endpoint of a
running countdown. A bracket wider than 50 µs contributes nothing. A bad clock sample, clock reversal
or zero count still rejects the attempt immediately. The two accepted endpoints must still be 10 to 50
ms apart. The same 64 boots passed after the change.

## PIT reference

Two full suite runs on the busy host failed normal startup after all ten PIT batches disagreed. A
first attempt rejected intervals when the write and both reads together took over 0.1% of the
interval. This passed in emulation but rejected all 30 intervals on nested KVM. A temporary trace of
the optimized clock test with `-accel kvm -cpu host -append 'pit report'` showed a minimum combined
cost of 498,636 TSC ticks, about 156 µs.

The [survey](../src/formats/calibration.npk) now measures extra delay relative to the shortest poll in
each interval. It adds any excess for the write and for the last low and first high reads together. An
excess above 0.1% excludes the interval. This estimates jitter. All three accepted readings must still
agree within 0.1%. There are at most 30 physical intervals and ten complete triples. The log counts
triples.

Ignoring excess delay failed the [host test](../tests/host/calibration_test.npk) at both levels. With
the check restored all 16 boots passed under `scripts/boot-test.py --kvm --repeat 4 'counter
calibration with the 8254' 'KVM clock masked with native fallback'`.

## Three workers

```sh
taskset -c 12 scripts/turn-share.py --local
taskset -c 12 scripts/turn-share.py --countdown
taskset -c 12 scripts/turn-share.py
```

The [runner](../scripts/turn-share.py) uses the optimized kernel and a 3.2 GHz guest TSC. Each run
accounts for exactly 6,400,000,000 ticks. The local runs start measurement at the first local
interrupt, after handoff. Only timer preemption rotates the three busy workers during the two seconds.
Each interval ends at the interrupt entry and goes to the worker interrupted there. The last interval
is clipped to the window.

| Source | Worker one | Worker two | Worker three |
| :--- | ---: | ---: | ---: |
| TSC deadline | 33.651% | 32.382% | 33.967% |
| Countdown | 33.357% | 33.186% | 33.458% |
| IRQ0 | 32.378% | 33.974% | 33.647% |

Every share was within 5% of one third. The runner checks the unrounded tick counts.

## Interrupt timing

The [timing script](../scripts/timer-latency.py) can start QEMU paused and ask its monitor for the one
vCPU thread. With `--vcpu` it moves just that thread to the chosen CPU before boot. Other processes
can still use that CPU. The script saves the entire guest output for each mode in a separate
`build/timer-*.log`, including failed runs.

```sh
scripts/build.sh -O2 tests/kernel/apic_test.npk
scripts/timer-latency.py --vcpu 1
scripts/timer-latency.py --vcpu 1 --classic
```

The first run preceded the change to countdown calibration. Each mode delivered exactly one interrupt
per request for all 1,000 intervals. None expired early. The shared host was busy throughout the run.

| Interface | Mode | Maximum lateness (ns) | At or above 100 µs |
| :--- | :--- | ---: | ---: |
| x2APIC | Countdown | 75,752 | 0 |
| x2APIC | TSC deadline | 72,422 | 0 |
| xAPIC | Countdown | 796,033 | 4 |
| xAPIC | TSC deadline | 2,562,500 | 15 |

On all four countdown misses and eleven deadline misses, the last guest poll preceded the requested
time. On the remaining four, the guest was still polling 2,980 to 3,515 ns past the target. All 19
gaps between the last poll and the sample after EOI exceeded 100 µs. The largest was 4,034,014 ns at
deadline request 24. The gap includes interrupt entry and any time the host did not schedule the
guest. These samples cannot separate those costs. The script rejected the xAPIC run.

With both calibration changes in place, `mpstat -P ALL 3 1` reported 0.10% idle overall. CPU 7 had the
most idle time at 0.67%. Both `scripts/timer-latency.py --vcpu 7` and the same command with
`--classic` failed. All 4,000 requests expired once and none early.

| Interface | Mode | Maximum lateness (ns) | At or above 100 µs |
| :--- | :--- | ---: | ---: |
| x2APIC | Countdown | 6,625,051 | 154 |
| x2APIC | TSC deadline | 4,888,426 | 218 |
| xAPIC | Countdown | 90,928,119 | 475 |
| xAPIC | TSC deadline | 19,263,647 | 424 |

For 1,238 of the 1,271 misses the last poll was at or before the target. In 1,270 cases at least 100
µs passed between that poll and the handler sample. The longest delay was at xAPIC countdown request
950, with 94,648,364 ns between poll and handler. The idle KVM check remains open.

## Recheck with the interrupted copy

On 2027-01-01, after integrating the SMAP changes on the same shared 16-vCPU Xeon Gold 6146
guest, the [test dispatcher](../tests/kernel/preempt_test.asm) uses 18 through 20 for the copy
and 21 for the local tick. Both tests had chosen 18 independently. In the optimized image the
two calls to `floor_switch` now appear under `smap_entry.outer` and `npk.switching.change`.

After the builds above, with QEMU 8.2.2 and the pinned SeaBIOS, I ran

```sh
mpstat -P ALL 3 1
scripts/timer-latency.py --vcpu 14
scripts/timer-latency.py --vcpu 14 --classic
taskset -c 14 scripts/turn-share.py --local
taskset -c 14 scripts/turn-share.py --countdown
taskset -c 14 scripts/turn-share.py
```

The host was 35.84% idle overall and CPU 14 was 60.67% idle before the run.
All 4,000 requests expired once and none early. Six missed the bound.

| Interface | Mode | Maximum lateness (ns) | Requests at or above 100 µs (zero-based) |
| :--- | :--- | ---: | :--- |
| x2APIC | Countdown | 633,763 | 100, 247 |
| x2APIC | TSC deadline | 126,900 | 659 |
| xAPIC | Countdown | 259,951 | 479, 596 |
| xAPIC | TSC deadline | 7,215,495 | 272 |

For all six, the last guest poll was before the target. The gap to the handler sample ranged
from 319,852 to 15,096,901 ns. The timestamps cannot distinguish host scheduling delays from
interrupt delivery time. The idle KVM check remains open. All three two-second share checks
passed, with individual shares from 33.160% to 33.659%.

## Keeping the clock survey off the legacy path

On 2027-01-01 on the same Xeon guest I repeated the preemption builds above with LLVM 20.1.8
and the [frame check](../scripts/stack-sizes.py) from `626b98cc26`. I compared the dispatcher
from `6d0328b` with separate guarded entry points for the handoff, shares and legacy tests.
`/usr/lib/llvm-20/bin/llvm-readobj --stack-sizes build/O2/preempt_test.stack.o` showed
`main` falling from 2,104 to 104 bytes and `trial` from 1,656 to 936. The shared clock setup
takes 648 bytes. I removed both old exceptions. The common guarded entry still needs space
for boot reservations.

In a disposable build I cleared the request after the last charge in `takeover`. During a
concurrent build, emulation also failed to start a control case. With the same images and
`scripts/boot-test.py --kvm 'scheduler tick'`, both pinned cases reached the pending request
assertion in `transfer_tick` and both partial turns passed. I removed the fault and ran
`scripts/test.sh` and the following checks with the CI QEMU and SeaBIOS.

```bash
cases=('scheduler tick' 'timer preemption' 'deferred switch' 'idle sleep'
       'timer switch during a program copy' 'local APIC timer')
scripts/boot-test.py --kvm "${cases[@]}"
scripts/boot-test.py --kvm --cpu host,-x2apic "${cases[@]}"
```

Both sets of 20 KVM boots passed. After emulation finished I repeated the three share commands
above on CPU 9. Worker shares ranged from 33.196% to 33.465%. Before the runs, `mpstat -P ALL 3 1`
reported 0.08% idle overall and 0.33% idle on CPU 9. The idle KVM timing check remains open.

After merging main through #103 on 2027-01-01 on the same machine, the reservation array lives in
kernel state. The two preemption exceptions remain unnecessary. `scripts/test.sh` passed 1,028 boots
and both KVM commands above passed 20 each. I repeated the three share commands on CPU 3 and saw
32.771% to 34.326%. Beforehand `mpstat -P ALL 3 1` reported 7.72% idle overall and 14.39% on CPU 3.

## Shared countdown calibration

On 2027-01-01 on the same 16-vCPU Xeon Gold 6146 guest, I merged main through #106 and used
the [M3.41 sampler](../src/formats/one_shot.npk) for the scheduler. With QEMU 8.2.2 and LLVM
20.1.8, `scripts/test.sh` passed 1,028 emulated boots. Both KVM commands above passed 20 each.
`scripts/plant.py pending-turn` cleared the request immediately after the final charge.
The unchanged kernels passed and the edited kernels failed at the [pending request
check](../src/nucleus/preempt_probe.npk) at both optimization levels. The runner finds the
line marked `at: pending_turn` in the edited tree.

`mpstat -P ALL 3 1` reported 19.93% idle overall after emulation. Before the three share
commands above on CPU 0, it reported 47.29% idle overall and 82.33% on CPU 0. Worker shares
ranged from 33.184% to 33.471%. I left the idle KVM latency check open.
