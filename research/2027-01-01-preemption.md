# Deferred turns and idle on the boot processor

On 2027-01-01 an Intel Xeon Gold 6146 at 3.20 GHz ran QEMU 8.2.2 on Linux. The Q35 guests had one processor and 128 MiB of RAM. Both runs used the [pinned tools](../.github/ci/pins.env) at `-O2`.

## Three busy workers

```sh
scripts/build.sh -O2 tests/kernel/preempt_test.npk
taskset -c 4 scripts/turn-share.py
```

The [runner](../scripts/turn-share.py) asks KVM for a host-model CPU with a 3.2 GHz guest TSC. The [workers](../src/nucleus/preempt_probe.npk) loop on the delivered tick count without yielding. The first worker starts a run of 10,000 PIT interrupts. At each timer entry [the handler](../tests/kernel/preempt_test.asm) reads the TSC before the scheduler sees that interrupt. It charges the time since the preceding entry to the worker it interrupted. A turn expires after 17 deliveries.

The first entry starts the window. The handler clips the last interval at 6,400,000,000 ticks, then leaves the totals alone. The runner checks the sum and requires each share to be within 5% of one third.

| Worker | TSC ticks | Fraction of two seconds |
| --- | ---: | ---: |
| First | 2,129,159,647 | 33.268% |
| Second | 2,144,012,159 | 33.500% |
| Third | 2,126,828,194 | 33.232% |

This measures elapsed time, including a host pause or the preceding interrupt and switch. It describes one sample on one virtual processor. CI checks the handovers independently of host timing.

## Cost of cleanup

On the same machine I compared the merged parent `90fd7aa` and this change. Both used the same pinned tools and the same CPU. Each row gives the range of two batch medians in TSC ticks. I ran the parent, this change twice and the parent again, first while `scripts/test.sh` ran the QEMU boots and again after it finished.

```sh
scripts/build.sh -O2 tests/kernel/lock_test.npk
scripts/build.sh -O2 tests/kernel/heap_test.npk
/usr/bin/time -f '%c switches' taskset -c 4 scripts/guard-cost.py
/usr/bin/time -f '%c switches' taskset -c 4 scripts/heap-cost.py
```

| Test load | Revision | Level 1000 | Level 5010 | Heap pair |
| --- | --- | ---: | ---: | ---: |
| During boots | Parent | 87.420–94.550 | 92.480–115.012 | 143.314–149.746 |
| During boots | M3.19 | 99.833–114.077 | 106.545–120.940 | 154.278–172.370 |
| After boots | Parent | 81.492–82.634 | 87.223–87.875 | 137.387–139.414 |
| After boots | M3.19 | 83.024–83.415 | 90.475–90.525 | 129.869–130.394 |

During the concurrent runs, both revisions exceeded the 100-tick guard limit and M3.19 also exceeded the 150-tick heap limit. The host reported 672–846 involuntary context switches per guard run during boots and 565–628 afterwards. All four runs after the suite passed both limits. The samples include scheduling delays, so these differences cannot isolate the cost of a single instruction.

## Sleeping with a pending IRQ

```sh
qemu-system-x86_64 -nodefaults -no-user-config -display none -serial stdio -no-reboot \
    -device isa-debug-exit,iobase=0x501,iosize=4 -machine q35 -smp 1 -m 128M \
    -kernel build/O2/preempt_test.elf -accel tcg,thread=multi -cpu max \
    -append 'guarded idle' -d in_asm,int -D build/idle.trace
/usr/lib/llvm-20/bin/llvm-objdump -d build/O2/preempt_test.elf
```

The debug exit returns status 1 on success. The first interrupt masks IRQ0. Boot unmasks the line with IF clear and observes bit 0 in the 8259A request register before going idle. The next time it unmasks the line and goes straight to sleep. On both wakes the timer handler checks the two bytes before the saved RIP and makes the parked worker ready. Boot sees IF clear and runs the worker.

The trace showed `fb` and `f4` in `npk.switching.idle_once`. Both hardware interrupts on vector `0x20` that woke boot saved RIP `ffffffff80113cd9`. The disassembly at those addresses was

```text
ffffffff80113cd7  fb  sti
ffffffff80113cd8  f4  hlt
ffffffff80113cd9  fa  cli
```

## Where a pending turn can run

- [Acquisition](../src/nucleus/lock.npk) pins before touching the list. Bad lock order or an exhausted list stops the kernel. A bad pair fails before the first pin. A rejected [return](../src/nucleus/unlock.npk) consumes no pin. Every successful guard return clears its list entry and releases its word before removing one pin.
- A token return can drop other owners. [Compiler cleanup](../src/floor/x86_64/floor.ll) restores the prior flag at `%gs:0x98` after `give_back`. A timer and a software retry both defer switching while that flag is set. The outer drop polls once the flag is clear.
- [Raw locks](../src/nucleus/spin.npk) stay masked through the depth decrement and drain. Only the outer caller that saved IF set may enable it again. The [cell loop](../src/nucleus/cells.npk) keeps `dropping` set across recursive releases even when it enables interrupts between objects.
- [Walk completion](../src/nucleus/deferred.npk) releases the table guard, tries pending work and polls even on a failed lookup. Early allocation closes before there are threads. The [area drain](../src/nucleus/areas.npk) releases the table guard directly with IF clear and `running` still set. A [private root](../src/nucleus/edits.npk) restores IF only after restoring the kernel root and finishing invalidation.
- [Local retries](../src/floor/x86_64/entry.asm) use vector `0xfb`. An interrupt frame with IF clear belongs to a masked caller. Entry still checks its interrupt list and drains work but cannot suspend it. The [return hook](../src/nucleus/trap.npk) reads the request after cleanup. If a real interrupt already served it, the retry has nothing to do. The [switcher](../src/nucleus/switching.npk) still checks the frame, root, active context, guard list and outstanding work before committing a turn.
