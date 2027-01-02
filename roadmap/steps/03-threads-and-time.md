# M3: Threads and time

One processor runs several kernel threads. Each can wait for work, an interrupt or a deadline. A stopped clock, a missed wake and a thread that cannot make progress need different tests.

**Ends with** 100 threads sleeping, waking each other and sharing locks under interrupts for a minute. Compare each thread's service with its share of the time it was runnable.

**Read first** [Threads, interrupts and waiting](../architecture.md#threads-interrupts-and-waiting), [Locks](../architecture.md#locks) and [owner checks](../architecture.md#owners). Try `git show prototype-2:src/nucleus/threads.npk` and `floor_switch` in `prototype-2:src/floor/x86_64/boot.asm`. The prototype assumes contiguous frames and has no retirement protocol. Use today's [areas](../../src/nucleus/areas.npk), [entry path](../../src/floor/x86_64/entry.asm) and [trap return](../../src/nucleus/trap.npk).

**Where to start.** Follow M3.1 → M3.14 → M3.15 → M3.16 for the first voluntary switch, then M3.17 → M3.35 → M3.2 → M3.18 → M3.19 for scheduled threads. M3.5 starts the independent clock work. Read **After** for dependencies. The higher numbers divide the original cards. The 10,000 thread lifetimes are in M3.35, the 4,000 timer switches in M3.18 and the sleeping idle processor in M3.19.

**Boundaries.** Keep raw contexts, guards, references and cleanup in the nucleus. Safe policy handles keys and numbers. When adding a token kind, check exact identity and lifetime on every release, test the wrong owner and restrict imports. Follow [the shared object rules](../patterns.md#a-shared-object) for a `hidden dyn` job. Check owner replacement and aliasing explicitly while [N21](../../research/findings.md#n21-assigning-a-new-guard-while-its-data-is-borrowed) and [N24](../../research/findings.md#n24-replacing-a-reference-or-a-whole-shared-object) remain open.

**Verification.** Keep both optimization levels and both emulated CPU models. CI checks state, counts and order with controlled inputs. Use [manual tests](../verification.md#rules) for host time, KVM latency and long runs, recording machine, command and date. Retain every seed and report the first mismatch. No time limit may serve as a measurement of fairness.

### M3.1 Threads

**After** M1.7, M1.11, M2.7, M2.11, M2.24, M2.25

**Files** `src/structures/thread_state.npk`, `tests/host/thread_state_test.npk`, `tests/{accept,refuse}/`

**Do** Write the transition rules before switching a stack. Use caller-owned slots and an opaque key containing an index and generation. Reserve a slot before creation. Publish it ready only after initialization. A failed creation releases its unpublished slot. Reuse changes the generation. Retire a slot if the generation would wrap.

One operation checks every transition. Admit the boot thread once as running. Dispatch takes a ready thread, yield returns it to ready, park makes it waiting, wake makes it ready once, and exit makes it ended. Track stack ownership separately. Claim the incoming stack before dispatch. An outgoing stack remains busy until the switch completes. A wake during that interval may mark the thread ready, but nobody may run or reap it yet. An ended thread can retain a join result after its stack is gone.

The nucleus will serialize changes and keep the only live table. A key alone conveys no memory access. Distinguish a stale key, a repeated wake and an impossible internal transition. Keep every rejected operation side-effect free.

**Done when** all state pairs are covered, including abort, duplicate dispatch, double finish, wake during switch, join after exit, full capacity, reuse and generation exhaustion. Compare a million seeded actions against a small independent model at both levels. No transition allocates. Compiler tests reject forging a key and writing its generation.

**Must catch** a delayed wake for the previous occupant of a recycled slot makes its new occupant ready.

**State** done (#60)

**As built** The [single-CPU table](../../src/structures/thread_state.npk) borrows caller storage. `thread_reserve` takes the lowest vacant slot. `thread_change` checks both keys and claims the incoming stack in the same operation as yield, park or exit. A rejected dispatch leaves the current thread running. `Leave` ends the handover. `Reap` records stack reclamation and `Collect` releases the result slot. Neither operation frees memory itself.

The [host model](../../tests/host/thread_state_test.npk) uses seed 314159. It checks every state and action pair and all ten destination states for each of the three switches. A separate trace starts near the last generation. [M3.16](#m316-switching-stacks-voluntarily) uses this table in the live switch test.

### M3.2 Taking turns

**After** M1.7, M2.15, M3.35

**Files** `src/kernel/turns.npk`, `src/nucleus/schedule.npk`, `tests/{host/turns,kernel/turns_test}.npk`

**Do** Start with a FIFO of ready keys and voluntary yield. Reserve a place per admitted thread before publishing it. The running thread, a blocked thread and the permanent idle thread have no queue entry. Maintain membership explicitly. A repeated wake never enqueues twice.

Keep `pick_next`, `became_ready` and `tick` in safe code. Pass in charged time and return a decision without pointers. The nucleus checks the decision against M3.1 under exclusion before committing. An invalid selection panics before the floor can observe an address. Give each turn a 4 ms budget. Test expiry with a synthetic clock before wiring the interrupt.

**Done when** a reference FIFO agrees through repeated wake, block, exit, yield and expiry at the exact boundary. A boot rotates three jobs and resumes the boot context when they finish. Empty, singleton, full and wrapped queues work. A deliberately stale policy answer stops with a named error.

**Must catch** adding the currently running thread a second time on yield.

**State** done (#66)

**As built** The [FIFO](../../src/kernel/turns.npk) has one place per worker and records each queued slot's position. The original group admitted four workers plus boot. [M3.36](#m336-larger-thread-groups) sizes it for up to 100 workers before any job starts. Boot plays idle and stays off the queue. A lone worker that yields renews its 4 ms budget on the same stack. The model charges synthetic nanoseconds. [M3.18](#m318-preempting-on-interrupt-return) adds charges from the PIT.

With IF clear the [nucleus](../../src/nucleus/schedule.npk) checks the current key and the proposed key against the live table and the queue head. Only then can the [switcher](../../src/nucleus/switching.npk) find the destination record. It commits the queue after the state transition succeeds. The incoming thread acknowledges its predecessor and collects it if it exited.

The [host model](../../tests/host/turns.npk) shifts entries on removal and scans for duplicates. Seed 11937 drives 50,000 operations at each capacity from zero through four. The [boot probe](../../src/nucleus/turns_probe.npk) alternates yields with charges of 3,999,999 ns and 1 ns. It parks three workers and wakes them in reverse order. A separate boot offers a previous occupant's key for a ready slot and checks the exact `InvalidSelection` site.

### M3.3 Waiting

**After** M2.35, M3.19

**Files** `src/nucleus/{wait,schedule,threads}.npk`, `src/kernel/levels.npk`, `tests/kernel/wait_test.npk`

**Do** Register before testing the condition. Publish a wait generation and a pending wake under a short interrupt-safe guard. Choose level 8,000 for the wait list and 8,500 for the ready queue, with strictly increasing acquisition. [Allocator levels](../../src/kernel/levels.npk) start at 9,000. Never take a lower-level object lock while holding either. Keep registration storage alive through unlink.

`wait_begin` returns the registration owner. The caller checks the predicate under its own synchronization. `wait_sleep` must consume an intervening wake or atomically commit the park. A wake between this commit and the physical switch counts. Use the stack claim from M3.1. On resume loop over the predicate. `wake_one` and `wake_all` can run in an interrupt without allocating. Drop the registration on success, error and early return. Use this primitive for joins.

Stop with `SleepWithLock` and the offending level before parking with any spin guard. Check the caller before taking internal guards. Sleeping guards in M3.4 are distinct.

**Done when** a one-slot channel passes 1,000,000 consecutive numbers. Force a yield before the predicate, after it and after committing the park. Verify wake before sleep, repeated wake, spurious wake, empty wake, registration cleanup and the exact panic. Bound the run and identify the stuck phase.

**Must catch** testing the condition before registration. Force the only wake into the gap.

**State** done (#69)

**As built** The [registry](../../src/nucleus/wait.npk) initially reserved a link for boot and each of four workers. [M3.20](#m320-several-wait-lists-and-interruption) extends each attempt to four lists. Each list and registration has a fresh number. The [token](../../src/nucleus/tokens.npk) encodes a registration number in the noncanonical address range. Dropping it unlinks only the matching generation in the current context. A wake marks the oldest unnotified link or all of them. Only parked workers need a place on the ready queue.

The [switcher](../../src/nucleus/switching.npk) checks for a spin guard before taking either internal lock. The wait list at 8000 can take the queue at 8500. On the boot processor IF stays clear across the decision to park and the queue commit. Both locks are free before the physical switch. An interrupt can make the outgoing worker ready then. Its stack remains claimed until the incoming thread acknowledges `Leave`.

A [join handle](../../src/nucleus/jobs.npk) keeps its own list identity through slot reuse. A worker registers, checks the result under its lock and parks if necessary. The target publishes the result before waking all joiners. Boot can run the queue and retry a join after supplying an event to a parked worker.

The [probe](../../src/nucleus/wait_probe.npk) yields on each side of the predicate. Moving registration after the second yield made the sender's only wake fail at both levels. The restored test interrupts the committed park through [vector 244](../../tests/kernel/wait_test.asm) and yields back after the handover. Vector 245 wakes two listeners after a spurious wake. A separate boot checks the exact `SleepWithLock` report.

Run `scripts/boot-test.py 'registered waits'` for the race cases and 10,000 consecutive transfers at both levels. Emulation runs the million-value case at `-O2` to keep the CI job bounded. `scripts/boot-test.py --kvm 'registered waits'` runs it at both levels. The last serial line identifies the phase or the start of the current batch of 100,000 transfers.

### M3.4 Locks that can be held while waiting

**After** M3.36

**Files** `src/nucleus/{sleep_lock,lock_list,tokens,unlock,threads,wait,sleep_probe}.npk`, `scripts/{check-repo,check-holds}.py`, `tests/kernel/sleep_lock_test.npk`

**Do** Implement `SleepLock<T>` at levels 1 through 999. Use the existing order and capacity checks. Give its guard a distinct token path and extend the compiler and repository refusal cases before lending data. Keep these types in the nucleus while N21 remains open. A sleeping guard survives a switch in its owner's list. It neither pins the CPU nor authorizes a spin release. Check the owner on every drop.

Start with a nonblocking acquisition. Refuse recursion, interrupt use and any acquisition while holding a spin guard. Test failure paths without leaking the reservation for a list entry. [M3.37](#m337-sleeping-lock-handoff) adds blocking acquisition and the original contention and fairness checks.

**Done when** a worker can hold a guard and its data through a switch and a registered wait. A peer must see the lock busy until cleanup. Check stale and foreign release, level violations, error cleanup, capacity and illegal borrows.

**Must catch** a stale token that releases the next owner of the same lock in the same list slot.

**State** done (#72)

**As built** [`sleep_try`](../../src/nucleus/sleep_lock.npk) claims an atomic word with a fresh serial and list index. A busy word leaves the serial and list untouched. The [guard](../patterns.md#a-sleeping-guard) borrows the lock. Both data access and [cleanup](../../src/nucleus/unlock.npk) require the current list's matching token. The spin path refuses sleeping levels. The list retains room for the two scheduler guards. Only yield and park can preserve sleeping guards. Exit, list retirement and group teardown still require empty lists.

The [probe](../../src/nucleus/sleep_probe.npk) keeps a pointer to an ordinary counter across a yield, a requested switch on interrupt return and a registered wait. The peer tests busy acquisition and a foreign return in the same slot. The other boots check levels, recursion, capacity and interrupt use. [Compiler checks](../../tests/accept/sleeping.npk) cover the lifetime of the lock, guard and pointer. The repository rejects direct reassignment under [N21](../../research/findings.md#n21-assigning-a-new-guard-while-its-data-is-borrowed). Using the current slot's token in place of a stale one released the replacement guard and caused `HeapBadHold` at both levels.

The original contention and two-million-increment tests move with the blocking path to [M3.37](#m337-sleeping-lock-handoff). Both dependent cards wait for it.

### M3.5 What time it is

**After** M1.7, M1.13

**Files** `src/formats/{scale,clock}.npk`, `tests/{host/clock,kernel/scale_test}.npk`, `scripts/`

**Read** [N27](../../research/findings.md#n27-wide-division-needs-runtime-helpers) and the “Time-Stamp Counter” chapter of the [Intel SDM](https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html).

**Do** Start with pure arithmetic. Use unsigned nanoseconds since the boot sample for `Instant`. Make a checked scale and shift from rational Hz. Convert elapsed cycles with a widened product and a shift, then check the range before narrowing. Handle negative deltas, saturation and a base change explicitly. Round deadlines up and verify the inverse against the forward conversion. A finite wait must neither wrap nor turn into “forever” by accident.

The pinned toolchain can emit missing helpers for 128-bit division. Use bounded shifts and subtraction where a 64-bit division cannot suffice. Keep a quotient and remainder, define zero and out-of-range failures, and bound the error from fixed-point rounding. No helper may require a host library or floating-point state.

**Done when** a Python integer oracle agrees on at least 100,000 seeded rate, interval and deadline cases, including zero, maximum, awkward divisors, years of elapsed time and rebasing. Feed runtime operands through both kernel builds. Check the actual result and that no unresolved arithmetic helpers remain.

**Must catch** multiplying before widening. Set the origin far enough back to overflow a 64-bit product while the result still fits.

**State** done (#74)

**As built** The [scale](../../src/formats/scale.npk) separates whole nanoseconds per cycle from a fractional multiplier with a fixed 64-bit shift. It corrects the estimate with the exact remainder. [Clock reads](../../src/formats/clock.npk) retain that phase across origins, report backwards and saturated samples, and leave every instant finite. Deadlines round up and refuse counter overflow. A change of divisor rounds the phase down by less than one unit of the new divisor.

The [oracle](../../scripts/clock-oracle.py) compares 180,014 cases at each level, including over 100,000 future deadlines checked at the chosen tick and its predecessor. The [kernel](../../tests/kernel/scale_test.npk) gets its operands at boot. The gate checks both objects for arithmetic helpers. Multiplying in 64 bits before widening failed host case 6 and the thirty-year boot check at both levels. The fault was removed. M3.22 supplies the counter.

### M3.6 The processor's own interrupt controller and timer

**After** M2.28, M3.19, M3.39

**Files** `src/nucleus/{apic,cpu,external,door,trap}.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/apic_test.npk`

**Read** Intel SDM volume 3, “Advanced Programmable Interrupt Controller”, and [M2.28](02-memory.md#m228-device-mappings-and-firmware-reads).

**Do** Bring up the local controller with all new sources masked. Detect APIC support, the live IA32_APIC_BASE mode and the x2APIC feature independently. Respect `clearcpuid` and legal mode transitions. For xAPIC authorize just the actual register page in [external.npk](../../src/nucleus/external.npk), exclude RAM aliases and use uncached, aligned 32-bit door accesses. For x2APIC use the documented MSRs and reserved-bit rules. Keep the interface private.

Reserve local vectors above the M4.2 device range, avoiding M4.4's messages. Install handlers before enabling delivery. Count `0xff` spurious interrupts without EOI, handle `0xfe` errors and acknowledge real local requests once via offset `0xb0` or MSR `0x80b`. Preserve the existing PIC test path and leave the tick source alone until M3.24.

**Done when** read back mode, ID and masks. Deliver a real local self-interrupt twice, verify in-service transitions and exercise spurious and error paths with a register model. Refuse unavailable modes and a conflicting mapping. Cover both interfaces on capable guests, recording which one actually ran.

**Must catch** issuing EOI on a spurious interrupt with another vector in service.

**State** done (#78)

**As built** The [test kernel](../../tests/kernel/apic_test.npk) starts the boot processor's [local controller](../../src/nucleus/apic.npk) with every LVT entry masked. It reads back the mode, ID, priority and masks before sending two self interrupts on vector `0xfa`. Each one takes a nested `0xff` before the real handler reads the ISR. Acknowledging the spurious vector loses the proof of service and fails the boot.

The [register model](../../tests/host/apic_test.npk) also covers errors on `0xfe`, unsupported modes and nonzero IDs. [Q35 runs](../../research/2027-01-01-local-apic.md) exercised xAPIC and x2APIC. The PIC supplies the initial tick in [M3.40](#m340-hand-the-scheduler-tick-to-the-local-timer).

### M3.7 Timers

**After** M2.15, M3.20, M3.40

**Files** `src/structures/timers.npk`, `tests/host/timers.npk`

**Do** Implement the per-CPU deadline index first. Give each distinct instant one tree key and each live timer a stable slot and generation. Chain equal instants in insertion order, including across cancellation and reuse. A stale handle cannot cancel a later use. Check plan and capacity before moving a payload. Reserve storage outside the interrupt and recheck before committing. Interrupt-side removal neither grows nor allocates.

Each mutation reports whether the earliest effective time changed, including when the last timer disappears. Coalesce only within an explicit, checked slack interval, never before the requested instant.

**Done when** a sorted model agrees for one million seeded operations, including 10,000 live timers, all equal deadlines, arbitrary removals, reused handles, maximum instants and rearm. Include owned payloads, refused reservations and exact heap totals.

**Must catch** removing the first of several equal deadlines drops the rest of the chain.

**State** open

### M3.8 The fair scheduler

**After** M3.26

**Files** `src/structures/fair.npk`, `tests/host/fair.npk`, `scripts/`

**Read** Stoica and Abdel-Wahab, “Earliest Eligible Virtual Deadline First”, 1995, [EEVDF overview](https://docs.kernel.org/scheduler/sched-eevdf.html) and [the scheduling probe](../../research/2026-12-31-scheduling.md).

**Do** Model the policy with a linear scan, no live clocks or threads. Charge elapsed execution before every membership change. Advance virtual time according to total runnable weight. A nonnegative lag means a task is eligible. Pick the earliest virtual deadline among eligible requests, breaking ties by thread number. Account for the current task exactly once. Define zero runnable weight, reentry and a change of weight or request mid-slice.

Use nice 0 weight 1,024. Derive the other integer weights from powers of 1.25 for nice −20 through 19, rounding once. Use a 3 ms default for npkos, with a separate per-thread slice. Bound lag saved across sleep to one request in either direction. Preserve debt on a brief sleep and account for changes in the total weight on return. Use integer arithmetic, checked rebasing and M3.5 for wide ratios. Write the equations, units and rounding rules beside the model.

**Done when** compare with an independent rational service model over long runs, random sleeps, simultaneous wakes and short requests for 2 to 100 threads. Check shares within 1% of service due while runnable, lag bounded by one request plus the largest request, and dispatch within one request for an owed wake with no earlier eligible competitor. Also verify ordering for a burst of owed wakes. A universal one-request latency bound is impossible when several such tasks need a full request at once.

**Must catch** discarding saved lag when a thread sleeps. Test both a frequently sleeping thread owed service and one trying to erase debt.

**State** open

### M3.9 Classes that go first

**After** M3.37, M3.28

**Files** `src/structures/realtime.npk`, `tests/host/realtime.npk`

**Read** [sched(7)](https://man7.org/linux/man-pages/man7/sched.7.html), [deadline scheduling](https://docs.kernel.org/scheduler/sched-deadline.html) and [the host defaults](../../research/2026-12-31-scheduling.md).

**Do** Model one CPU. Deadline precedes FIFO and round robin, then fair scheduling. For deadline, normalize a zero period to the relative deadline. Validate 1,024 ns ≤ runtime ≤ deadline ≤ period < 2⁶³ ns. Account for admitted runtime over period with conservative rounding, replacement and release. Cap admitted utilization at 95%. Do not claim a schedulability guarantee for arbitrary constrained deadlines. Track remaining runtime, absolute deadline, throttling and replenishment. Use the published constant bandwidth server rules on wake and yield.

FIFO and round robin share static priorities 1 through 99, highest first. A FIFO task keeps its place after higher priority preemption. An RR peer rotates after 100 ms of execution and resumes a partial turn. Define a shared high-priority budget of 950 ms per second, charging each interval once. Preserve a chance for normal work even during overload.

**Done when** a simulated timeline checks every ordering, same-priority yield, unexpired RR portion, replenishment and throttle. Test zero period, invalid triples, an exact 95% fit, just above the cap, failed replacement with the old reservation intact and sums near overflow.

**Must catch** rounding utilization down so many small reservations exceed the cap.

**State** open

### M3.10 Work for later

**After** M3.21, M3.26

**Files** `src/kernel/later.npk`, `src/nucleus/work.npk`, `tests/kernel/work_test.npk`

**Do** Provide `later(queue, move job)` and `later_at(instant, …)` for a named queue. Separate short work and work that can wait for disks. Preallocate submission storage or return failure without consuming the job. A queue grows when all workers wait, up to 32. Run each job outside the queue lock. Reuse M3.17's job boundary.

Give accepted work sequence numbers. A flush waits for every submission through a captured cutoff, including running work completed out of order. Track gaps. Define the inclusion of delayed jobs, cancellation and shutdown. Reject a worker waiting for its own completion. M3.31 adds final actions and M3.32 handles the pending memory work.

**Done when** one worker preserves FIFO, a job submits another, parallel workers finish out of order, a full queue refuses safely, a delayed job can be cancelled and shutdown drains through its cutoff. Exercise the worker cap and a failed worker start.

**Must catch** returning from `queue_flush` while an earlier job is still running.

**State** open

### M3.11 Interrupts as threads

**After** M3.30, M3.32

**Files** `src/nucleus/{pic,trap,interrupts}.npk`, `src/kernel/interrupts.npk`, `tests/kernel/irq_test.npk`

**Read** Intel 8259A, the local APIC virtual-wire description, the PC16550D data sheet and [the port claim](../../src/nucleus/ports.npk).

**Do** Start with the legacy PIC and a dedicated QEMU serial boot. Keep the local timer active. Establish and verify the virtual-wire route, masks and EOI rules explicitly. M4.2 adds I/O APIC routing and movable vectors. Preserve the bounded IRQ0 tests and spurious IRQ7 and IRQ15 handling.

Have `interrupt_serve(line, name, move handler)` register a handler and its worker before unmasking. The hard handler identifies the source, masks as required, acknowledges the controller and signals a preallocated wake. No sleeping or allocation there. A FIFO thread at priority 50 services the device, accounts for pending arrivals and unmasks only once the source is quiet. Use a controlled takeover of the existing COM1 claim in the test. Keep panic output independent and avoid a second claimant.

**Done when** send a numbered stream of 100,000 bytes at `-O0` and `-O2` with explicit host flow control. Verify every byte, forward progress of another job, no overrun, and delivery after rearm. Test an asserted level with a model and inject a second request while the thread runs.

**Must catch** unmasking before the threaded handler has made the level source quiet.

**State** open

### M3.12 Noticing that something hangs

**After** M1.14, M3.26

**Files** `src/kernel/watch.npk`, `src/nucleus/{threads,unwind}.npk`, `tests/kernel/watch_test.npk`

**Do** Measure how long a runnable switch has been due without a switch or idle entry. After 10 seconds the timer reports the processor and running thread. Separately report an uninterruptible wait exceeding 120 seconds. Arm these checks as deadlines even when the ordinary scheduler tick is off. Only independent evidence of progress resets the first watch. Mere timer entry cannot count. M4.4 adds detection of a CPU taking no interrupts.

Snapshot names, generations, reasons and bounded frames without the locks a stalled thread might hold. Validate sleeping stacks against live ownership and stop a walk if its bounds cannot be trusted. Rate-limit repeated reports.

**Done when** with controlled time check both thresholds on either side, the right name and frames, and no false alarm under sustained work, extended idle or an interruptible wait. Exercise real timer delivery and both full durations by hand. A sleeping thread that exits during inspection cannot leave a dangling trace.

**Must catch** feeding the watch from the stalled thread or from every tick without checking progress.

**State** open

### M3.13 All together, for a minute

**After** M2.12, M3.23, M3.33, M3.34

**Files** `tests/kernel/torture.npk`, `tests/boot/cases.toml`, `scripts/boot-test.py`, `research/`

**Do** Start 100 threads from a command-line seed. Print it before the first action. Mix spin and sleeping locks in order, timed waits, creation and exit, allocation, final releases, one-shot jobs, queued work and interrupts. Track the expected owners and wake reasons, allowed transitions, accepted jobs, progress and service due. Quiesce all producers, drain, join and verify the inventory. Print the seed, phase and the last bounded event history on a mismatch.

Run a five-second case in CI with deterministic assertions. Allow longer runs by hand. Record the image, CPU, QEMU command and external inputs. A seed reproduces the choices of the generator. To reproduce an interleaving use compatible single-thread TCG settings and capture external events with [QEMU record/replay](https://www.qemu.org/docs/master/system/replay.html). Verify replay against an event digest. Do not promise exact replay from `-icount` alone.

**Done when** 20 seeds pass at both optimization levels for a minute each by hand. Check per-thread service within the M3.28 bound for the fair workload, all invariants and final counts. Save the commands and results. Replay at least one captured run and compare its event sequence.

**Must catch** each fault from this milestone that a focused test misses on some runs. Record how many seeds expose it and add a deterministic interleaving to the focused test.

**State** open

### M3.14 A lock list and a reservation per thread

**After** M2.12, M2.32, M3.1

**Files** `src/nucleus/{threads,lock_context,reserve,heap,tokens}.npk`, `src/floor/x86_64/layout.toml`, `tests/kernel/reserve_test.npk`

**Do** Give each context a stable, aligned [lock list](../../src/nucleus/lock_list.npk) and a stable `HeapSlot`. Adopt the existing boot pair. Keep the interrupt list per CPU. Activate a context with IF clear. Exercise the selector on the boot stack before any live switch. Limit the test operation to its test kernel.

A [reservation hold](../../src/nucleus/tokens.npk) contains the address of its slot. Switch the active slot pointer. Never copy the contents over the boot slot. Use storage with a stable address and an unambiguous token classification. An interior address in an ordinary heap allocation cannot be accepted as a block return. Check the active slot, list identity and live owner before cancellation. Update every path that reads `s.kept`, including resize, allocation, retirement and probes. Interrupts must neither consume nor disarm a thread's reservation.

Refuse retirement with occupied entries, a dying chain, a live reservation or an active stack. Unwind partial construction in reverse order.

**Done when** two contexts can each arm an equal-sized block, alternate, allocate in an interrupt and finally consume their own addresses. Test unspent cancellation, a spent but live owner, nested refusal, wrong-context cleanup and failure at each allocation. Retain all existing reserve, area and list checks.

**Must catch** the second context overwrites the first context's armed block.

**State** done (#61)

**As built** [Contexts](../../src/nucleus/threads.npk) use M3.1 keys. The boot slot stays in kernel state. Each additional context takes a lock list and a 32-byte token slot. Failed construction returns the list and aborts the key. The [processor layout](../../src/floor/x86_64/layout.toml) keeps the active heap slot at `%gs:0x88`. [Token cleanup](../../src/nucleus/tokens.npk) requires both the exact slot and a live owner in the active list.

Only [reserve_test](../../tests/kernel/reserve_test.npk) selects contexts on the boot stack. It alternates two armed 96-byte requests across interrupts and checks their actual addresses. The low-memory case exhausts each allocation in turn. Retirement accepts an unpublished or ended context after checking the stack claim, list and slot. [M3.15](#m315-stacks-and-panic-bounds) includes the stack area in rollback and reclamation. [M3.16](#m316-switching-stacks-voluntarily) installs the slot pointer with the list in the real switch.

### M3.15 Stacks and panic bounds

**After** M1.14, M3.14

**Files** `src/nucleus/{stacks,threads,unwind}.npk`, `src/kernel/panic.npk`, `tests/kernel/thread_stacks.npk`

**Do** Allocate a guarded `Purpose.Stack` area for each new thread. Budget at least 32 KiB of checked space, 8 KiB below the limit for the floor and any header separately. Round up to whole pages. Keep both unmapped guards and the full `Area` owner. Keep the boot stack, four IST stacks, interrupt stack and panic stack independent.

Store a bounded, owned name and usable bounds in stable storage. Keep a lock-free snapshot for the panic path. During handover the unwinder can recognize either live range by saved RSP. It must never spin for an interrupted writer or chase a freed record. Publish the new range before changing RSP and retire the old range only after leaving it. Use a test hook at each publication step.

**Done when** synthetic saved frames near both ends unwind within one range. Reject a link into another stack, either guard, a header or a retired area. Check names and guard addresses, roll back every failed acquisition and compare the final frame inventory. M3.16 exercises actual exhaustion.

**Must catch** retiring the old bounds before moving RSP loses the interrupted trace.

**State** done (#62)

**As built** Each [new context](../../src/nucleus/threads.npk) owns an [eleven-page mapping](../../src/nucleus/stacks.npk) between guards. The 96-byte header starts at the initial stack top. It holds the full area owner, bounds and a copy of 1–32 printable ASCII bytes. Leave 8 KiB above the mapping base for the floor. Boot keeps its own stack and has `top == 0` in its context.

With IF clear, call `show_context` for the incoming thread after dispatch and before moving RSP. Call `leave_context` for the outgoing one on the new stack. A two-bit mask publishes independent copies in kernel state. The [reader](../../src/nucleus/unwind.npk) runs on the same processor as the suspended writer. This storage must become per-CPU before parallel switches. The floor saves RSP at `%gs:0x90` on entry to the panic path for checks without a trap frame.

The [probe](../../src/nucleus/thread_stack_probe.npk) uses synthetic frames and samples the handover through vector 2 on IST1. It checks each allocation boundary, both guards, name ownership and the final frame inventory. [M3.16](#m316-switching-stacks-voluntarily) runs code on these stacks.

### M3.16 Switching stacks voluntarily

**After** M3.15

**Files** `src/floor/x86_64/{entry.asm,floor.ll,layout.toml}`, `src/nucleus/{door,threads}.npk`, `tests/kernel/threads_test.{npk,asm}`

**Read** AMD64 System V ABI, [“Function Calling Sequence”](https://www.ucw.cz/~hubicka/papers/abi/node10.html), [Intel SDM](https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html) volume 3, “Task Management”, and [the prototype experiment](../../research/2026-12-31-a-kernel-in-nitpick.md#threads).

**Do** Add a private switch through the door. Start with boot and two fixed test continuations. Use generated fields. Save RBX, RBP, R12 through R15, return address and RSP. Build the first frame for the same restore path with a valid SysV call alignment, an empty frame chain and a nonreturning entry. Check both assemblers and the optimized call site.

With IF clear and the kernel root active, check the selected key, stack claim and saved range. Save the outgoing 36-byte error trail (count and eight sites). Install identity, active list and reservation, unwind snapshot, kernel top, TSS.RSP0, limit, trail and RSP together. Device depth, device list, ISTs and panic state stay with the CPU. Keep the interval with mismatched RSP and limit entirely in assembly. Protect the handover against a dedicated fault at each step.

On the incoming stack finish publishing the new state and release the old busy flag with release ordering as the last access to the old record. Pair that with acquisition before dispatch or reclamation. Resume each caller with its own IF. No pointers into outgoing frames, guards or scheduler lock may be needed by the incoming thread.

**Done when** voluntary switches preserve register sentinels, active tokens, different partial error trails and IF in both directions. Verify the TSS and limit on first entry and resumption. A checked overflow and a guard fault each identify the right thread. A forced early reclaim is refused.

**Must catch** omitting the error trail on a voluntary switch. A test must inspect every site before any fresh error can overwrite it.

**State** done (#63)

**As built** The [fixed group](../../src/nucleus/switching.npk) keeps the table, backing slice and three records at stable addresses. Each starts with a generated `Switch`. The boot context adopts its guarded stack. A new stack ends in a 56-byte restore frame with a zero RBP. Its first return reaches an aligned call of a nonreturning continuation.

With IF clear, check the kernel root, key, claim, list, slot and saved RSP before dispatch. Publish both ranges across [the switch](../../src/floor/x86_64/entry.asm). On arrival withdraw the actual predecessor, acknowledge `Leave` and release its atomic claim last. Both reuse paths load that claim first. A resumed call restores its own IF.

The [probe](../../src/nucleus/switch_probe.npk) visits boot → first → second → boot → second → first → boot. The [assembly test](../../tests/kernel/threads_test.asm) takes three debug exceptions per switch and checks six register sentinels and all nine trail words before returning to Nitpick. Separate boots exercise the checked limit on first and the lower guard on second. Only the switch probe selects these fixed continuations.

### M3.17 Starting and finishing a job

**After** M3.16

**Files** `src/kernel/job.npk`, `src/nucleus/{jobs,threads}.npk`, `tests/kernel/threads_test.npk`, `tests/{accept,refuse}/`

**Do** Declare `pub trait:Job = { func:run = NIL(Self->:self); };`. Use a private shared wrapper with a `hidden dyn` field and a `Kept` in the thread record. Transfer the job once through `thread_start(name, move job)`. Bound its name. Check all capacity and fallible storage before publishing the thread. Follow the [reserve policy](02-memory.md#m224-the-reserve-and-fallible-allocations) for compiler allocations, including the construction of the trait object itself. Do not promise fallible boxing where the compiler can panic.

Call `run` only in the new thread. On a returned error save its code and lines before logging or cleanup can change them. A failed compiler check still reaches `failsafe`. Drop the job on a safe stack with no spin guard. Publish the result before waking a joiner. Transfer control to a live continuation on exit, even when no other job is runnable.

**Done when** success and a relayed error both end once. Check the log, trail, name and exactly one drop, including creation failures. Reject a job borrowing a vanished local and a shared job with an unprotected mutable field. A job that fails a bounds check panics.

**Must catch** publishing a job before the last fallible allocation lets a rejected start execute.

**State** done (#64)

**As built** The [switcher](../../src/nucleus/switching.npk) reuses the contexts and guarded stacks from M3.15. Boot starts [jobs](../../src/kernel/job.npk) up to the group's capacity. A rejected start consumes its input and aborts any reserved key. Only a fully seeded and owned worker can become ready.

[Boxing and assignment](../../src/nucleus/jobs.npk) reserve the concrete box, one list element for the owners, the result and the shared wrapper separately. The shared cell still depends on the emergency reserve. Passing an already boxed job can panic before the call. See [N28](../../research/findings.md#n28-moving-a-job-between-threads) for the list and the restriction on borrows.

The worker copies the error and trail before dropping the job, logs the result, publishes it and exits to the next ready worker or boot. The [probe](../../src/nucleus/job_probe.npk) checks the owners at each step, including denial of the last reservation. The serial test checks the original and relayed lines and a separate panic in a named worker. [M3.35](#m335-joining-and-reclaiming-a-thread) separates the result lifetime from the stack.

### M3.18 Preempting on interrupt return

**After** M2.35, M3.2

**Files** `src/floor/x86_64/{entry.asm,floor.ll}`, `src/nucleus/{pic,trap,schedule}.npk`, `tests/kernel/preempt_test.{npk,asm}`

**Do** Use the bounded 8254 test source first. End the interrupt and set `reschedule` at `%gs:0x28`. Nested interrupts only request a switch. Keep the [outer return hook](../../src/nucleus/trap.npk), including the departing-list check and deferred cleanup, on the interrupt stack. A fresh interrupt from that hook also has depth one. Exclude that path, exceptions and IST returns from switching.

Have the outer hook prepare a validated decision with IF clear and enough stack. Preserve the interrupted error trail around the hook itself. The floor restores it when `floor_trap` returns, before `floor_after_interrupt` runs. Return completely from the shared stack before saving the outgoing continuation. On the thread stack there may be only the floor reserve left. Use an assembly tail and the saved frame for the final handover. Leave no suspended frames on the shared stack. Restore the right trail for an interrupted or voluntary continuation. Do not change the early images that lack a scheduler.

Allow preemption only with zero pin count, no raw lock, no table edit, no active drain, no pending context publication and the expected root and list. Preserve the request if unsafe. M3.19 supplies the deferred path.

**Done when** 4,000 actual timer switches between four busy threads preserve sums, register sentinels, partial error trails and stack limits. Interrupt near the checked limit and interrupt the return hook. Verify that a subsequent interrupt can fill the device stack before the original thread resumes. Retain the M1 and M2 return tests.

**Must catch** leaving the trail out of a timer switch. Use distinct live trails and let the handler raise and handle its own error.

**State** done (#67)

**As built** [Boot groups](../../src/nucleus/switching.npk) install callbacks for the timer, the outer return and resumption. The [controller](../../src/nucleus/pic.npk) charges one programmed period per delivered tick after EOI, rounded down to whole nanoseconds. The 298-cycle divisor takes 17 deliveries to exhaust a 4 ms turn. A pending request survives a pinned return.

[Entry](../../src/floor/x86_64/entry.asm) passes a zero limit for reentry from the device stack. The [hook](../../src/nucleus/trap.npk) still checks the departing list and drains cleanup. On an eligible return the scheduler validates and commits the handover. Assembly leaves the device stack, then saves six registers and a return address below the aligned frame. Only the exact saved pointer for that interruption may fall below the checked limit. A resumed interrupt borrows a fresh device stack to acknowledge the switch with the incoming list active. The [floor](../../src/floor/x86_64/floor.ll) protects all nine trail words around both paths.

The [test](../../src/nucleus/preempt_probe.npk) starts with a masked delivery on boot and one voluntary lap. The [busy loops](../../tests/kernel/preempt_test.asm) unmask IRQ0 only at the checked limit. Each turn ends on the seventeenth delivery. The next worker overwrites the unused device stack. The first return hook with a pending turn takes another device interrupt and a nested one. The handler and hook each raise and handle their own error. Skipping the trail save only for the interrupted stacks stopped both builds at `wrong_trail`. Normal boot still runs one context.

### M3.19 Deferred switches and idle

**After** M3.18

**Files** `src/nucleus/{preempt,unlock,spin,deferred,schedule}.npk`, `src/floor/x86_64/entry.asm`, `tests/kernel/preempt_test.npk`

**Do** Service the pending request on the first safe exit. Audit every pin decrement, including failure paths, the ends of raw locks, table walks and drains, and restoration of IF. Finish token cleanup before a handover. Leave requests pending across nested exclusions. Do not yield from an arbitrary destructor with a borrowed subsystem pointer. Use a bounded check at safe boundaries and retain interrupt-return polling.

An empty queue selects idle with interrupts disabled. Recheck readiness and pending work under exclusion, then issue `sti` and `hlt` in one floor operation. Return with a defined IF. Keep idle off the ready queue.

**Done when** a pending tick survives two guards and runs the other thread at the outer release. Exercise a low-level spin guard with IF set, an interrupt-masking pair, reentry during cleanup and a table walk. Three busy threads share two seconds to within 5% by hand. Check idle reaches HLT with a QEMU trace and wakes on the next interrupt, including one pending before STI.

**Must catch** switching under a spin guard. A peer needs the same lock. Detect the illegal switch directly and keep a timeout for the deadlock.

**State** done (#68)

**As built** The [floor](../../src/floor/x86_64/floor.ll) checks the request after restoring IF, after compiler cleanup and on an explicit poll at the last pin or the end of a walk. [Vector `0xfb`](../../src/floor/x86_64/entry.asm) takes the same outer return path as a device interrupt. Neither path may suspend a compiler drop. The [audit and measurements](../../research/2027-01-01-preemption.md) cover the release paths, three shares of a two-second window and the idle trace.

The [probe](../../src/nucleus/preempt_probe.npk) holds two guards across the seventeenth timer delivery. The peer checks the lock words before taking the same lock. Allowing a pinned caller through `can_leave` failed there at both levels. A software interrupt after the last pin also caught an early switch with IF clear. Entry now requires IF in the saved flags. Other turns cover an interrupt-masking pair, a raw lock, a table walk, two pins and reentry while unmapping both queued and immediately returned areas.

[`idle_once`](../../src/nucleus/switching.npk) runs on boot with IF clear. It drains pending work and rechecks before `sti; hlt; cli`. The [test handler](../../tests/kernel/preempt_test.asm) checks the two instruction bytes before the saved RIP and wakes a parked worker twice. The first request is already pending at the controller before `sti`. Normal boot still has no worker group.

### M3.20 Several wait lists and interruption

**After** M3.3

**Files** `src/nucleus/{wait,threads}.npk`, `tests/kernel/wait_test.npk`

**Do** Let a single wait attempt arm several lists. Own each link independently. Use a common generation and elect a single winning reason. Register one list at a time, recheck all conditions, unlink losers before reusing the attempt. A failed registration rolls back its predecessors. An interrupt never follows a sleeping thread's raw stack address.

Supply `Interrupted` for stop requests and a hook for pending signals. M6 wires real signals. Test a synthetic timeout racing the other reasons, and connect live deadlines in M3.26. Specify how a new event is observed after the previous attempt won.

**Done when** a thread on two lists wakes from either and resumes only once for simultaneous events. Interleave interruption, timeout, ordinary wake and cancellation at every boundary. Exhaust link storage, reuse both lists and prove a stale notification cannot wake the next attempt.

**Must catch** leaving the losing registration linked across a new wait.

**State** done (#70)

**As built** The [group](../../src/nucleus/switching.npk) reserves four links per context. Each link has an independent owner and serial. The first serial also identifies the attempt. List wakeups follow the order each link joined its list. A fifth link or a duplicate consumes the registration and releases every link already added.

The [registry](../../src/nucleus/wait.npk) elects one of `Notified`, `Interrupted`, `TimedOut` and `Cancelled` under the wait guard. Only that election can enqueue a parked worker. The first token release closes the attempt. The last permits reuse. A directed notification carries just a `WakeId`. The owner of a condition publishes changes even after a wake loses, and the worker registers again before [checking every condition](../patterns.md#several-wait-lists).

`request_stop` checks the thread key and the completion list identity. A stop remains pending through the worker's next interruptible wait, even if a different reason already won. Ordinary joins remain uninterruptible. The signal hook checks pending state with IF clear before the park decision. M6 supplies the signal source and [M3.26](#m326-timed-waits-and-tickless-idle) supplies live deadlines.

The [race probe](../../src/nucleus/wait_race.npk) tests 24 combinations of delivery point and first event. [Vector 246](../../tests/kernel/wait_test.asm) reads copied identities and tries all competing reasons. Leaving the second link in place after the first won failed the next registration's inventory at both levels. The [two-worker probe](../../src/nucleus/wait_probe.npk) checks FIFO order, publication between registrations and a change after a spurious wake. Run `scripts/boot-test.py 'several wait' 'registered waits' 'thread joins'`.

### M3.21 Initialize once

**After** M3.37

**Files** `src/nucleus/once.npk`, `scripts/sharing.py`, `tests/kernel/once_test.npk`, `tests/{accept,refuse}/`

**Do** Publish a complete value with release ordering. A ready reader uses one acquire load and a read-only borrow tied to the owner. Put competing readers to sleep using the same register-before-test rule. Call the maker without a spin guard. Choose and document a retry on a returned error, wake all waiters on each outcome and diagnose recursive initialization. Admit shared payloads only under the shared field rules.

**Done when** 20 simultaneous readers see the same multiword value and the maker runs once on success. Fail the first attempt and observe one retry. Test recursion and an escaping borrow. Inspect the optimized ready path for one load and no wait.

**Must catch** publishing readiness before writing the final field, with a forced yield in between.

**State** done (#81)

**As built** A [cell](../../src/nucleus/once.npk) holds one optional slot and a wait list. A worker claims the empty cell with its stable scheduler identity. A second claim by the same worker gives `RecursiveOnce`. Competitors register, recheck and park without a spin guard. On error only the caller receives the error. The cell becomes empty and all waiters can try again. On success the worker publishes the filled slot and wakes the list. A [read-only view](../patterns.md#initializing-once) contains zero or one elements. The [compiler tests](../../tests/accept/once.npk) cover the owner lifetime, writes, construction and the `OnceValue` bound. [Repository checks](../../scripts/sharing.py) follow shared fields and nested borrows.

The [probe](../../src/nucleus/once_probe.npk) yields between words, then counts nineteen parked peers on each attempt. A woken peer claims the retry before the original maker rejoins. Publishing a pair with the last word still zero before the yield stopped both cases at both optimization levels. The [IR check](../../scripts/check-once.py) requires the slot store before release, a broadcast on each outcome and one atomic load without waiting in the optimized reader. Run `scripts/boot-test.py 'initialize once'` with and without `--kvm`.

### M3.22 Measuring the cycle counter

**After** M3.5

**Files** `src/formats/calibration.npk`, `src/nucleus/{cpu,door,clock,pic}.npk`, `src/kernel/time.npk`, `tests/{host/calibration_test,kernel/clock_test}.npk`

**Read** Intel SDM volume 2, CPUID and RDTSC, Intel 8254 data sheet, [KVM clock](https://docs.kernel.org/virt/kvm/x86/msr.html) and [guest feature results](../../research/2026-12-31-processor.md).

**Do** Check TSC support through the processor table, including `clearcpuid`. Read with documented ordering. Check maximum leaves, units and all divisors. A complete leaf `0x15` gives crystal Hz times EBX divided by EAX. Leaf `0x16` reports processor specifications and cannot establish TSC frequency.

Provide a fallback with 8254 counter 2. Serialize the shared control port, preserve speaker state and leave counter 0 alone. Observe actual transitions. Take three 50 ms samples and use the median. Bound every poll by iterations as well as cycles, even when the counter is stuck. Without an invariant rate, require consistency within 0.1%, retry at most ten batches and log the outcome. Reject an unverified or unavailable source with a diagnostic. Keep the earlier boot timer tests independent of calibration.

The device registration lifetime and the publication protocol need their own fault tests. The hypervisor source moves to [M3.38](#m338-the-kvm-clock), the million-read and guest-second checks to [M3.39](#m339-monotonic-time-on-the-boot-processor). Users of the working clock wait for M3.39.

**Done when** the tests model absent, stopped, unstable and contradictory sources. Boot both emulated models and Q35 with `pit=off`, forcing the PIT path, including a bounded refusal with no usable reference. Verify that counter 0 can still deliver an interrupt after calibration.

**Must catch** waiting forever on a missing PIT. A constant input must hit the independent iteration bound.

**State** done (#75)

**As built** The [processor table](../../src/nucleus/cpu.npk) records the TSC feature and optional crystal ratio. [Calibration](../../src/nucleus/clock.npk) checks for forward progress. It takes a complete invariant crystal rate directly. Otherwise the [survey](../../src/formats/calibration.npk) requires three consistent intervals and checks any crystal claim against their median. [The log](../../src/kernel/time.npk) records the source, rational Hz, stability and batch count or the refusal.

The [host test](../../tests/host/calibration_test.npk) timed out at both levels with the iteration bound removed. Restoring it made both pass. The [boot test](../../tests/kernel/clock_test.npk) exercises counter 2, missing hardware, masking and the shared control port. See the [measurements and commands](../../research/2027-01-01-calibration.md). Normal boot uses the clock installed by [M3.39](#m339-monotonic-time-on-the-boot-processor).

A [follow-up](../../research/2027-01-01-calibration.md#scheduling-gaps-during-measurement) filters delayed edge observations before grouping accepted intervals in threes. Every rejected interval still counts toward the original 30 attempts. Two accepted samples alone give no rate. The agreement and hardware timeout checks are unchanged.

### M3.23 Civil time and the battery clock

**After** M3.39

**Files** `src/formats/calendar.npk`, `src/nucleus/rtc.npk`, `src/kernel/time.npk`, `tests/host/calendar.npk`

**Read** MC146818A data sheet, time and calendar registers and registers A and B.

**Do** Convert Gregorian dates from 1601 through 9999 to signed seconds from the Unix epoch and back. Keep subseconds separate. Validate every component and handle negative timestamps with floor division. Use an explicit century policy until M4.12 supplies firmware information.

Serialize ports `0x70` and `0x71` in the nucleus. Preserve the NMI mask policy. Wait for a stable reading with update-in-progress clear, two matching complete samples and a retry limit. Decode the status bits for BCD or binary, 12 or 24 hours and noon or midnight. Reject invalid digits and a missing clock without blocking monotonic time. Store wall time as an offset from an associated monotonic sample.

**Done when** Python's UTC calendar agrees for 100,000 random dates and boundary years. Test 1900, 2000, 2100, pre-epoch seconds, rollover while reading, a stuck update and all encodings. Boot QEMU with a specified RTC base and move wall time backwards without moving a monotonic deadline.

**Must catch** treating 12 AM as noon or accepting the mixed fields from a midnight update.

**State** done (#83)

**As built** The [sampler](../../src/formats/rtc_sample.npk) requires two matching snapshots under one [port claim](../../src/nucleus/rtc.npk). The boot processor reads the RTC as UTC in 1970 through 2069 until [M4.12](04-all-processors.md#m412-fixed-firmware-registers) supplies century information. A failed read leaves wall time unavailable. The [calendar](../../src/formats/calendar.npk) applies the offset in signed seconds and normalized nanoseconds. Only the clock test can change it after installation.

The [host oracle](../../scripts/calendar-oracle.py) checked 100,312 dates per level. The [register model](../../tests/host/rtc_test.npk) caught both a 12 AM conversion to noon and a torn snapshot during rollover. Both faults were removed. The [guest](../../tests/kernel/clock_test.npk) moved wall time back across 1970 without changing a monotonic deadline. See the [commands and results](../../research/2027-01-01-civil-time.md).

### M3.24 One interrupt at a deadline

**After** M3.6

**Files** `src/nucleus/{apic_timer,apic_io,apic_probe,local_irq}.npk`, `src/formats/one_shot.npk`, `tests/kernel/apic_test.npk`, `scripts/timer-latency.py`

**Read** Intel SDM volume 3, “APIC Timer” and “TSC-Deadline Mode”.

**Do** Implement `timer_set(instant)` and explicit cancellation. In TSC deadline mode program LVT timer bits 18:17 to binary 10. Order the xAPIC LVT store before writing MSR `0x6e0` as the manual requires. Zero disarms. For a due deadline queue immediate service. Without that feature calibrate the divided countdown against the M3.39 clock with bounded waits. Round up, chain intervals beyond the counter range and recheck actual time on delivery.

Test cancellation, a delayed vector for a previous arm and reprogramming in the handler. The hardware driver and the scheduler handoff are separate changes. [M3.40](#m340-hand-the-scheduler-tick-to-the-local-timer) retains the handoff, three-worker run and idle KVM latency requirement before [M3.7](#m37-timers).

**Done when** exercise countdown with `clearcpuid=tsc_deadline_timer` and deadline mode on a guest exposing it. Check the actual mode. Schedule 1,000 random intervals from 10 µs to 10 ms in each mode. No logical expiry runs early. Recheck an already overdue target. Measure delivery against the requested time and fail the manual test at 100 µs or more.

**Must catch** encoding a past target as zero so the timer never fires.

**State** done (#79)

**As built** [Vector `0xf1`](../../src/nucleus/local_irq.npk) acknowledges a real in-service request and rechecks the current absolute deadline. A [test kernel](../../tests/kernel/apic_test.npk) starts the timer with IRQ0 idle. It replaces a pending request, simulates exhaustion of the first count for an hour-long target, checks that the handler arms the hardware again and cancels it. Writing zero for a past target failed both delivery cases at both levels under TCG and KVM.

The [timing runs](../../research/2027-01-01-local-timer.md) found late deliveries under nested KVM. The scheduler handoff and idle-host qualification belong to [M3.40](#m340-hand-the-scheduler-tick-to-the-local-timer).

### M3.25 Dispatch and cancellation

**After** M3.7

**Files** `src/nucleus/{timers,tokens}.npk`, `src/kernel/timers.npk`, `tests/kernel/timers_test.npk`

**Do** Make `timer_start(@queue, instant, move job)` return an owner. Serialize insertion, earliest-time changes and rearming with the local queue. The handler claims due entries, programs the next interrupt and hands jobs to a dedicated kernel thread through preallocated storage. Execute outside the queue lock. Recheck cancellation at the transition to running. A pending cancellation must prevent a new start even if the item has left the tree.

Dropping the owner never waits or takes a possibly held queue lock. Mark cancellation through stable storage and defer unlink if necessary. A running job retains everything it uses. `timer_stop` consumes the owner and waits for completion. Reject synchronous stop from that job, a device handler or a spin guard before blocking.

**Done when** 10,000 random timers fire in order. Force cancellation on both sides of the claim and start transitions. Verify no callback after synchronous stop, self-drop and drop under a lock the job wants. Check the last cancellation disarms and a new earlier timer immediately replaces the old target.

**Must catch** leaving the old interrupt armed after inserting an earlier timer.

**State** open

### M3.26 Timed waits and tickless idle

**After** M3.25

**Files** `src/nucleus/{wait,timers,schedule}.npk`, `tests/kernel/{wait_test,timers_test}.npk`

**Do** Connect `thread_sleep(until)` and `wait_sleep` directly to wake records with no callback allocation. Resolve `TimedOut`, `Interrupted` and ordinary wake once per generation. Make a stopped timer and an obsolete wake harmless after reuse. Recheck a deadline that passes during registration.

Arm the earliest of the queue, a required scheduling event and any watchdog check. Omit a periodic scheduling tick when there is no competitor. A single budget-limited thread still needs an expiry. A transition from one runnable thread to two must restore scheduling.

**Done when** exercise each outcome, ties, cancellation while delivery is pending, a lone sleeper and the first new competitor. Compare exact arm decisions in CI. With no work measure fewer than ten interrupts per second by hand, then prove a new timer wakes the idle CPU.

**Must catch** suppressing the only wake because there is no runnable competitor.

**State** open

### M3.27 Finding the first eligible deadline

**After** M3.8

**Files** `src/structures/{fair,tree}.npk`, `tests/host/fair_index.npk`

**Do** Index ready entities by (deadline, thread number) with the least eligible time in each subtree. The current [tree](../../src/structures/tree.npk) has unique 64-bit keys, replacement on equality and no aggregate. Extend it with tests or use a separate augmented index. Do not truncate times or lose a tie. Maintain minima on insert, split, delete, merge, charge, weight change and rebase. Reserve all storage before a thread becomes visible.

**Done when** compare each winning key with M3.8 for one million operations, including 10,000 runnable threads, tied keys, all but one ineligible and a split that cannot reserve storage. Recompute aggregates independently. Check visited nodes against tree height and fanout. No pick or requeue allocates.

**Must catch** a stale minimum after deleting the earliest eligible leaf hides the next winner.

**State** open

### M3.28 Charging real execution

**After** M3.27, M3.36

**Files** `src/kernel/{fair,schedule}.npk`, `src/nucleus/schedule.npk`, `tests/kernel/fair_test.npk`

**Do** Install the tested policy behind M3.2. Charge service from monotonic samples at switch, tick and membership changes. Exclude interrupt work and idle. Recheck an earlier eligible deadline on wake. Preserve the unused part of an interrupted request and handle a late tick without charging the next thread. Bound the work with IF clear.

Feed the same scripted arrivals and sleeps into a test clock and the host model. Record actual runnable intervals and service separately for live runs.

**Done when** the kernel selects the reference sequence under controlled time. By hand run the M3.8 mixes with 2 to 100 threads on the live timer and require shares within 5% of service due. Check sleeping, weight change, repeated interruption, counter rebasing and idle restart.

**Must catch** charging a long interrupt to the interrupted thread.

**State** open

### M3.29 Budgets and scheduling policies

**After** M3.9

**Files** `src/kernel/{realtime,schedule}.npk`, `src/nucleus/schedule.npk`, `tests/kernel/realtime_test.npk`

**Do** Integrate the model with charging and one-shot interrupts. Program the next budget boundary even when there is only one runnable task. Replenish an exhausted task before considering idle. Include deadline, FIFO and RR work in the cap. A failed policy change preserves queue position and budget.

Give batch tasks their normal weight without wakeup preemption. Give idle-policy tasks weight 3 and keep them distinct from the idle loop. Preserve the requested policy identity for `SCHED_EXT` with no BPF scheduler and use normal fair scheduling. Keep syscall validation, privileges and limits in M6.16.

**Done when** repeat the M3.9 cases in a boot with controlled time. Check that ordinary work advances against a runaway, interrupt work is accounted for, batch shares evenly with an ordinary peer of the same weight, and idle-policy work runs. Verify policy readback through the internal interface.

**Must catch** letting the only runnable real-time thread run past exhaustion without an armed interrupt.

**State** open

### M3.30 Lending priority

**After** M3.29

**Files** `src/nucleus/sleep_lock.npk`, `src/kernel/schedule.npk`, `tests/kernel/inversion_test.npk`

**Read** [Priority inheritance](https://man7.org/linux/man-pages/man2/futex.2.html) for the later M6.10 interface.

**Do** Separate base and effective priority. Lend through up to 32 ownership edges, detect a cycle or an excessive chain before committing and unwind partial changes. Requeue a boosted runnable owner. Recompute from all remaining donors on cancellation, timeout, handoff, unlock and exit. Respect the lock order and budget accounting. Specify the treatment of a deadline waiter and charge inherited execution without creating free runtime.

**Done when** simulate and boot the low-owner, medium-runner, high-waiter inversion. Exercise two donors, a blocked owner, a change of base priority, timeout, chain lengths 32 and 33 and a cycle. Every surviving thread ends with the expected effective priority and budget.

**Must catch** leaving an inherited priority in place after the final donor withdraws.

**State** open

### M3.31 Final actions

**After** M3.10

**Files** `src/nucleus/{tokens,work,threads}.npk`, `tests/kernel/ending_test.npk`

**Do** An `Ending` owns a preallocated job and link. Final release must not wait, allocate, run the job or take a lock that the interrupted code might hold. Transfer once to the current program thread's return list or to a guaranteed worker path for kernel and device contexts. Keep all referenced resources alive.

Implement the return drain before user mode exists. Use a test continuation and wire the real return in M5.4. Drain new work queued by a final action and hand off anything still pending when a thread exits. Preserve synchronous effects such as closing the last pipe endpoint before returning to the program.

**Done when** an owner dropped under a guard, in an interrupt, in a returning thread and during exit runs its final action exactly once in a sleepable context. Include chained final actions, full ordinary queues, allocation refusal and an interrupted return drain.

**Must catch** an interrupt puts its job on the interrupted thread's private return list, where it can remain forever.

**State** open

### M3.32 Memory cleanup by a worker

**After** M2.31, M3.31

**Files** `src/nucleus/{deferred,cells,threads,work}.npk`, `tests/kernel/{hold_test,ref_test}.npk`

**Do** Hand off eligible pending area and cell chains to a worker once scheduling is available. Preserve the current early boot and scheduler-free drains. Detach links with IF clear, preserve descriptor lifetime and make a new arrival during drain request another pass. The worker must run with the kernel root and no spin or table guard. Keep the frame allocator and token paths independent of worker creation.

Do not park with cleanup visible only through a disappearing lock list. Drain or transfer it before retiring the context. Include nested releases, a sleeping worker and the no-memory path.

**Done when** all M2 cleanup tests still pass. In a scheduled boot drop areas and a 10,000-object chain under guards, private roots and nested interrupts. Force arrivals at the final empty check and retire the originating thread. Verify progress without allocation and the complete inventory after flush.

**Must catch** clearing the worker wake flag after a new chain has arrived.

**State** open

### M3.33 Shared lines and removal

**After** M3.11

**Files** `src/nucleus/{interrupts,tokens}.npk`, `src/kernel/interrupts.npk`, `tests/kernel/irq_test.npk`

**Do** Let several handlers identify their own device. Count consecutive requests nobody claimed. Reset on an acceptance. At 100,000 unclaimed requests keep the line masked and log once. Exercise this with a synthetic controller as well as the serial path.

Dropping the registration prevents new claims immediately. Mask while changing membership, preserve surviving handlers and let a worker finish teardown after outstanding callbacks. Do not reuse the vector or its generation while an old delivery can reach it. `interrupt_stop` also waits for completion before the driver can give up device storage. Reject self-wait, interrupt and spin-held stop.

**Done when** remove and install handlers while interrupts arrive. Test a pending claim, a running callback, self-drop, a remaining peer, the last removal and reuse. Compare counts at 99,999 and 100,000, with a claimed event in between. A synchronous stop leaves no callback or device access in flight.

**Must catch** reusing a vector while the last handler can still unmask it.

**State** open

### M3.34 Panic restart and diagnostic snapshots

**After** M1.12, M3.12

**Files** `src/kernel/{watch,panic,words}.npk`, `src/nucleus/door.npk`, `src/floor/x86_64/entry.asm`, `scripts/boot-test.py`

**Do** Provide bounded snapshots of thread states, frames, memory and timers for the future console and `/proc/sysrq-trigger` handlers. Keep reporting usable on the panic stack without heap allocation or blocking. Test panic with the normal console and scheduler locks occupied.

Parse `panic=N` with overflow checks. Preserve the existing stop behaviour when absent or zero. For a positive delay use bounded polling independent of timer interrupts. After the report try a bounded keyboard-controller reset, then the floor's triple-fault fallback. M4.12 supplies the ACPI reset register for use before those attempts. Only the panic path may request a reset.

**Done when** a dedicated QEMU test sees the complete expected panic marker before a requested reset. Cover a missing controller and a stuck one. An unexpected reset still fails every ordinary boot. Compare snapshots in running, waiting, retired and memory-pressure cases.

**Must catch** accepting a triple fault before the report as evidence of a requested restart.

**State** open

### M3.35 Joining and reclaiming a thread

**After** M3.17

**Files** `src/nucleus/{threads,jobs}.npk`, `tests/kernel/threads_test.npk`, `scripts/frames.py`

**Do** Return an owned join handle. Keep thread execution independent of the handle. Dropping it detaches without waiting. Support `thread_join(@t)` before and after completion, reject self-join and consume a result once. Initially yield cooperatively to a runnable target. M3.3 replaces repeated yields with a registered wait.

On a different stack collect an ended thread only after observing the busy flag clear. Drain pending cleanup, retire the list and reservation storage, and release the area outside scheduler locks. Separate the join result's lifetime from the stack. Ensure the last exit can return to a permanent boot or idle context.

**Done when** start and end 10,000 threads with joins, detaches, immediate exits, returned errors and recycled keys. After draining, compare heap, lock slots, area registry and free frames with a warmed baseline. Test the last runnable thread and a join after its stack was recycled.

**Must catch** releasing the stack from its own exit path. Assert the invariant before touching the mapping.

**State** done (#65)

**As built** A [job](../../src/nucleus/jobs.npk) and its `Join` each hold a reference to the same completion. Its lock protects publication and consumption. Dropping the handle detaches without changing execution. A complete result never needs a lookup by key.

The [switcher](../../src/nucleus/switching.npk) originally yielded through the [FIFO](#m32-taking-turns) without a guard while the target was runnable. [M3.3](#m33-waiting) parks the joiner on the target's completion list. Only boot can start jobs. A worker can join its peer. Self-joins and cycles fail. The incoming thread acknowledges `Leave`, checks the phase and both stack claims, drains pending work and retires the resources before `Collect`. [Stack release](../../src/nucleus/stacks.npk) checks a local address before reading the header.

The [probe](../../src/nucleus/job_probe.npk) warms the permanent area classes with a peer join. It then runs 10,000 workers with early and late joins and drops, checks stack and slot reuse and compares the drained counts. The [host inventory](../../scripts/frames.py) allows exactly six permanent stack mappings and one descriptor frame per occupied class. The join case gets the memory sweep's time allowance for the mapping and switch work. The [fixed handle](../../research/findings.md#n29-returning-a-popped-owner-through-a-guard) in the peer test uses a by-value loan.

### M3.36 Larger thread groups

**After** M3.20

**Files** `src/kernel/turns.npk`, `src/nucleus/{switching,turns_probe,wait}.npk`, `tests/host/turns.npk`, `tests/kernel/turns_test.npk`

**Do** The [group](../../src/nucleus/switching.npk), [FIFO](../../src/kernel/turns.npk) and [wait registry](../../src/nucleus/wait.npk) originally admitted four workers plus boot. M3.4 needs 20 live contenders and M3.28 exercises up to 100. Reserve stable storage for the requested capacity through 100 before publishing the group. Keep one queue place per worker, one additional thread slot for boot and four wait links per context. Check sizes and roll back failed reservations before installing scheduler callbacks.

Avoid copying whole tables onto a stack ([N16](../../research/findings.md#n16-reading-a-field-can-load-the-whole-structure-in-llvm-ir)). Keep selection and wake allocation-free. Bound interrupt work by the admitted capacity. Preserve FIFO order per list without scanning the entire registry again for every broadcast recipient. Release storage only after every stack claim, registration and callback has retired.

**Done when** retain the small FIFO model and test wrap, full admission, wake and stale keys at 20 and 100. In a kernel admit that many simultaneous workers, refuse one extra, park all on two lists, wake them in order, recycle the last slot and compare the drained allocations to a warmed baseline. Exercise a failed reservation and a successful retry.

**Must catch** a group that admits a worker beyond the storage reserved for its queue position or wait links. Exercise the highest admitted key through park, wake and collection.

**State** done (#71)

**As built** The [switcher](../../src/nucleus/switching.npk) checks the worker count and layout, then reserves one heap block. It contains the group header, saved records, thread slots, one [queue place](../../src/kernel/turns.npk) per worker and four wait links per context. Boot has no queue place. Failure to adopt boot returns the block. Teardown checks the claims, worker owners and registrations with IF clear and disables scheduler callbacks before returning the block.

The [registry](../../src/nucleus/wait.npk) links entries in insertion order. A broadcast makes one pass under the registry guard. A winning link stays in place until token cleanup. The [host model](../../tests/host/turns.npk) exercises sizes zero through four, 20 and 100 using a [single slice](../../research/findings.md#n30-writing-through-one-of-two-slices) for the FIFO and position index.

The [boot tests](../../src/nucleus/turns_probe.npk) deny allocation, retry, fill the group and reject another job both before dispatch and while all workers are waiting. Worker one yields to put the links out of slot order. After the first broadcast only the highest slot is free. Its replacement joins a second broadcast with all four links in use, including boot's. The second run must match the first run's free frame count after draining. Shortening the queue by one caused `InvalidSelection`. Shortening the wait slice by one caused `OutOfBounds` in the last worker. Both faults failed at both sizes and optimization levels.

### M3.37 Sleeping lock handoff

**After** M3.4

**Files** `src/nucleus/{sleep_lock,switching,door,unlock,sleep_probe}.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/sleep_lock_test.npk`, `tests/{accept,refuse}/`, `scripts/`

**Do** Finish the blocking path of [M3.4](#m34-locks-that-can-be-held-while-waiting). Enqueue contenders in order, hand ownership to the first live waiter before making it runnable, and skip cancelled tickets. Keep the lock unavailable to newcomers until that successor drops it. Use the same levels and guard cleanup as nonblocking acquisition. Reject stale releases after handoff. Test failure paths without leaking the reservation for a list entry.

**Done when** 20 threads each increment the same ordinary counter 100,000 times. Verify the sum and a turn for each continuously queued contender in any 20 grants. Check FIFO under contention, cancellation, stale release, level violations, surviving a switch and illegal borrows. Include a stop before a grant and one after a grant. Verify the complete run on KVM and keep a bounded contention case in CI.

**Must catch** releasing a contended lock without waking its successor.

**State** done (#73)

**As built** [`sleep_take`](../../src/nucleus/sleep_lock.npk) tries the same claim as `sleep_try`. On contention a worker keeps a ticket and the word's address in its [scheduler record](../../src/nucleus/switching.npk). The ticket serial gives the arrival order. While any worker waits for a lock, release examines at most 100 records for the oldest ticket on this word. The boot processor keeps IF clear from the failed claim to the park and from selection to the atomic transfer.

A stop before selection withdraws the ticket. A later stop leaves the grant intact. Only a grant or cancellation wakes a contender. [Cleanup](../../src/nucleus/unlock.npk) transfers ownership even under a spin guard. In that case the last spin guard drains the list of workers to wake. No list entry stays reserved across a failed acquisition.

The [probe](../../src/nucleus/sleep_probe.npk) queues slot one last, checks every grant against the expected counter and worker, and verifies the final sum. CI runs 2,000 grants at both levels and two million at `-O2`. Run `scripts/boot-test.py --kvm 'sleeping lock handoff'` for both full runs, cancellation, stale returns, simultaneous grants and guard order. Omitting the wake failed the 2,000-grant check at both levels. Selecting the lowest worker slot caused `Unreachable` on the first out-of-order grant at both levels.

### M3.38 The KVM clock

**After** M2.14, M3.22

**Files** `src/nucleus/{cpu,clock,kvm}.npk`, `src/formats/calibration.npk`, `src/kernel/time.npk`, `tests/{host/calibration_test,kernel/clock_test}.npk`

**Read** [KVM CPUID](https://docs.kernel.org/virt/kvm/x86/cpuid.html), [KVM-specific MSRs](https://docs.kernel.org/virt/kvm/x86/msr.html), [owned pages](02-memory.md#m214-pages-with-an-owner) and M3.22.

**Do** Accept a hypervisor rate only for an identified, advertised interface with known units. Check maximum leaves, signature and the KVM clock feature before touching its MSR. Honor `clearcpuid`. Keep the shared page live for the entire registration. Disable the registration before dropping the owner, including on every refusal. Order the two version reads around the fields. Require matching even versions and bound retries independently of the clock. Validate the multiplier, signed shift and all arithmetic before using a rate.

Choose among the crystal, KVM and the M3.22 reference. Preserve the consistency check for a non-invariant counter. Treat contradictory data explicitly. Record the source, rate, stability and reason for any fallback. Keep the native path usable without a hypervisor.

**Done when** models cover missing leaves, wrong signature, zero factors, extreme shifts, concurrent updates, permanent odd versions, contradictory rates and the exact order of registration, disable and release. Force each fallback on the emulated CPUs and KVM where available. Test Q35 with `pit=off` with and without an advertised clock. Record the actual interfaces exercised.

**Must catch** consuming a torn sample across a version change or releasing the page while the hypervisor can still write to it.

**State** done (#76)

**As built** The [processor table](../../src/nucleus/cpu.npk) recognizes KVM's second clock interface. The [probe](../../src/nucleus/kvm.npk) reads a versioned sample from a shared page and disables the MSR before giving the page back. Without an invariant TSC it checks three intervals between four registrations. The [survey](../../src/formats/calibration.npk) checks a crystal claim against the verified rate and uses the native path when KVM is unavailable.

The [model](../../src/nucleus/kvm_probe.npk) failed at both levels when unequal even versions were accepted and when disable was omitted. Both faults were removed before running on KVM. The [optimized check](../../scripts/check-kvm.py) covers the real MSR writes, volatile reads, comparison and cleanup. See [the boots and commands](../../research/2027-01-01-kvm-clock.md). Normal boot still logs delivered interrupts.

### M3.39 Monotonic time on the boot processor

**After** M3.38

**Files** `src/nucleus/{clock,door,journal}.npk`, `src/kernel/{time,log}.npk`, `src/npkos.npk`, `tests/kernel/clock_test.npk`, `scripts/`, `research/`

**Read** [M3.5](#m35-what-time-it-is), [M3.22](#m322-measuring-the-cycle-counter) and [M3.38](#m338-the-kvm-clock).

**Do** Install the calibrated source at boot. Preserve early diagnostics and independence of the earlier boot timer tests. Publish unsigned nanoseconds with an atomic maximum. A late or backwards sample must neither wrap nor hide a permanent stall. Bound detection without depending on the clock under test. Define the failure and recovery paths. Keep an explicit diagnostic when every reference fails. Preserve finite deadlines and phase on a rebase. Use the clock for the log once available. M4.8 compares processors and adds the HPET fallback.

**Done when** one million reads never go backwards, including under timer interrupts. Model absent, stopped, unstable and contradictory sources. Boot both emulated models and Q35 with `pit=off`, forcing each fallback, including a bounded refusal with no usable reference. By hand compare one guest second with host monotonic time at the serial markers to within 0.1% and record all samples, the machine, date and command.

**Must catch** a delayed reader publishing an older value over a newer one, and a stopped counter masked indefinitely by the maximum.

**State** done (#77)

**As built** [Normal boot](../../src/npkos.npk) installs the calibrated [clock](../../src/nucleus/timekeeper.npk) before entering the guarded stacks. [Publication](../../src/formats/monotonic.npk) raises an unsigned atomic maximum. It reports a stall after 64 attempts without progress and recovers when a fresh sample advances. [Journal records](../../src/nucleus/journal.npk) carry early interrupt counts or monotonic microseconds. A missing reference leaves the early format and a diagnostic.

The [host test](../../tests/host/monotonic_test.npk) failed with an unconditional store and separately with equal times accepted as progress. Both faults were removed. The [kernel](../../tests/kernel/clock_test.npk) checks one million reads across 32 IRQ0 deliveries. All eight [guest seconds](../../research/2027-01-01-monotonic.md) were within 0.1% of the host interval.

### M3.40 Hand the scheduler tick to the local timer

**After** M3.41

**Files** `src/nucleus/{pic,apic,apic_timer,scheduler_tick,switching}.npk`, `tests/kernel/preempt_test.npk`, `scripts/{turn-share,timer-latency}.py`

**Read** [M3.24](#m324-one-interrupt-at-a-deadline), [deferred switches](../patterns.md#deferred-switches-and-idle) and the [guest results](../../research/2027-01-01-local-timer.md).

**Do** Hand the scheduler tick over from the 8254 without losing pending work. Mask and quiesce IRQ0, account for elapsed service once and preserve an outstanding reschedule request. Check the timer claim with IF clear. Keep the PIC available for the M3.11 serial test. Do not switch stacks inside either handler. Check expiry, rearm and cancellation through a worker switch.

**Done when** recheck three busy threads against the M3.19 share bound and an already overdue target. Exercise a pending IRQ0 at handoff and the existing legacy timer tests. On idle KVM measure every interrupt against the requested time and require less than 100 µs lateness. Run `scripts/timer-latency.py` for 1,000 intervals of 10 µs to 10 ms in each mode. Check actual modes, keep every sample and investigate any missed bound. No logical expiry may run early.

**Must catch** clearing the pending reschedule request while switching timer sources. Hold a pin across the last old tick and check the next worker runs on release before the next timer interrupt.

**State** in work (m3.40/scheduler-tick)

**As built** The [scheduler tick](../../src/nucleus/scheduler_tick.npk) charges the elapsed part of the current turn when the [PIC](../../src/nucleus/pic.npk) masks IRQ0 and stops recurring edges. The next committed worker gets a fresh 4 ms deadline. A switch to idle cancels the arm. The [probe](../../src/nucleus/preempt_probe.npk) checks the original deadline during a partial turn and holds a pin across expiry with another edge pending. Clearing the pending request after the last charge failed at both compiler levels. Replay with `scripts/plant.py pending-turn`.

The [guest results](../../research/2027-01-01-scheduler-tick.md) cover the two local timer modes, the three workers and the remaining timing check. Counter 2 excludes imprecisely observed edges within the original 30 intervals. The scheduler uses the [M3.41](#m341-resample-a-delayed-apic-counter-read) countdown sampler when TSC deadline mode is unavailable.

### M3.41 Resample a delayed APIC counter read

**After** M3.24

**Files** `src/formats/one_shot.npk`, `src/nucleus/apic_timer.npk`, `tests/host/one_shot_test.npk`

**Read** [the timer measurements](../../research/2027-01-01-local-timer.md) and [monotonic readings](../patterns.md#reading-monotonic-time).

**Do** During calibration one long pause between the two clock reads can spoil the final counter sample. Keep the masked countdown running and try a fresh pair of clock readings around a fresh count. Allow at most eight reads per endpoint. Reject a bad clock, time reversal or zero count immediately. Keep the 50 µs width bound, the 10–50 ms observation interval, the poll limit and three calibration attempts.

**Done when** deterministic host cases cover the last allowed read, exhaustion, invalid readings and the width boundary. Run both local timer modes under emulation and KVM where available. Leave the idle KVM delivery requirement in M3.40 intact.

**Must catch** accepting a counter read between clock readings 50,001 ns apart. A later, precise reading with a different count must win.

**State** done (#106)

**As built** The [driver](../../src/nucleus/apic_timer.npk) supplies one count and the surrounding clock readings to the [same loop](../../src/formats/one_shot.npk) as the [host test](../../tests/host/one_shot_test.npk). Each endpoint gets up to eight reads. A retry discards the entire observation at that endpoint. The next clock sample must be at least as recent as the previous pair's final timestamp. A bad reading or zero count ends the attempt. Only two accepted midpoints 10 to 50 ms apart with decreasing counts can set the rate.

Accepting 50,001 ns returned the first count instead of the next precise sample. The test exited with status 11 at both levels. Allowing only one read restored the original refusal and gave status 15. Replay with `scripts/plant.py count-width` and `scripts/plant.py count-retry`. The [guest checks](../../research/2027-01-01-local-timer.md#slow-reads-during-calibration) cover repeated countdown starts under emulation and both APIC interfaces under KVM. The scheduler handoff still requires the idle KVM delivery test in M3.40.
