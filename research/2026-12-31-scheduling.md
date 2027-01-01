# What Linux reports for a scheduling request

On 2026-12-31 the [probe](scheduler.c) ran on x86-64 Ubuntu Linux `7.0.0-56-generic`, on an Intel Xeon Gold 6146 virtual machine with 16 logical processors. No BPF scheduler was active. Each request changes only the child making it, retains its inherited nice value and reads the kernel's answer with `sched_getattr`. These are returned attributes. They do not measure how long the child ran.

```sh
mkdir -p build/m3-review
cc -Wall -Wextra -Werror -std=c11 research/scheduler.c -o build/m3-review/scheduler
uname -srmo
lscpu
cat /sys/kernel/sched_ext/state
cat /proc/sys/kernel/sched_{rt_period_us,rt_runtime_us,rr_timeslice_ms}
build/m3-review/scheduler
```

The state was `disabled`. The configured real-time period was 1,000,000 µs, the budget 950,000 µs and the round-robin quantum 100 ms.

| Requested policy | Requested runtime (ns) | Returned policy | Returned runtime (ns) |
| :--- | ---: | :--- | ---: |
| Normal | 0 | Normal | 2,800,000 |
| Normal | 1 | Normal | 100,000 |
| Normal | 100,000 | Normal | 100,000 |
| Normal | 2,000,000 | Normal | 2,000,000 |
| Normal | 1,000,000,000 | Normal | 100,000,000 |
| Batch | 2,000,000 | Batch | 2,000,000 |
| Ext | 0 | Ext | 2,800,000 |

[Linux's EEVDF description](https://docs.kernel.org/scheduler/sched-eevdf.html) covers custom slices and sleeping threads. [The extended class](https://docs.kernel.org/scheduler/sched-ext.html) uses ordinary fair scheduling when no BPF scheduler is loaded. The probe confirms that policy 7 still reads back as 7 here. [M6.16](../roadmap/steps/06-processes.md#m616-calls-for-the-scheduler) can exercise that ABI independently of [loading BPF schedulers](../roadmap/later.md). Kernels built without the class can reject that policy.

Use the [scheduling manual](https://man7.org/linux/man-pages/man7/sched.7.html) for the class rules. Test relative service with an explicit slice. The default on this host need not be the default of another kernel or machine.
