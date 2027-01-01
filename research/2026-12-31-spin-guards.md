# An uncontended spin guard on KVM

On 2026-12-31 an Intel Xeon Gold 6146 at 3.20 GHz ran QEMU 10.2.1 with KVM on logical CPU 12. The Q35 guest had one host-model virtual processor and 128 MiB of RAM. The kernel used the [pinned tools](../.github/ci/pins.env) at `-O2`.

```sh
scripts/build.sh -O2 tests/kernel/lock_test.npk
taskset -c 12 scripts/guard-cost.py
```

[The guest](../tests/kernel/lock_test.npk) alternates between levels 1000 and 5010 for eleven rounds. Each batch starts with an unlocked counter, IF set and the interrupt controller inputs masked. [The probe](../src/nucleus/lock_probe.npk) warms the lock and checks the interrupt flag, preemption count and highest active level before timing.

Each of the million iterations takes the lock, checks the owner through `data`, increments the protected counter and lets the compiler release the guard. Level 1000 leaves IF alone. Level 5010 saves IF, disables interrupts and restores IF on release. The final value must be one million. The guest checks that IF is set again and that the list and preemption count are clear. Serial output and these checks are outside the interval. No loop cost is subtracted.

In `build/O2/lock_test.s` the loop in `npk.lock_probe.guard_ticks` calls `npk.lock.take`, checks the active list at `%gs:0x38`, increments the value with an overflow check and calls `npk.tokens.let_go`. Both reads of the timestamp counter have `lfence` before and after `rdtsc`.

| Lock level | Median TSC ticks per guarded increment | Range of batch averages |
| :--- | ---: | ---: |
| 1000 | 72.548 | 71.949 to 77.169 |
| 5010 | 77.846 | 76.897 to 79.215 |

The [runner](../scripts/guard-cost.py) checks the level and iteration count on every line and requires both medians to be below 100 ticks. A TSC tick measures elapsed time. The core clock may run at another frequency and the host can deschedule the guest. These samples measure one hot lock on one CPU. They say nothing about waiting for another CPU.

## Batch totals

TSC ticks in delivery order, one row per round.

```text
level 1000  level 5010
  72784826    77845792
  72408010    77469142
  72537152    77225396
  71949444    78102338
  77168692    79214636
  73567224    78327746
  75631686    77378888
  72139106    76896806
  72547774    77861100
  73042594    77851658
  72245034    77726052
```
