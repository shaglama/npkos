# M3: Threads and time

Many things go on at once on one processor. Threads wait for each other, for a time, or for an interrupt, and nobody waits forever without being noticed.

**Ends with**: a kernel in which 100 threads sleep, wake each other, share locks and are interrupted for a minute, while each gets its fair share to within a few percent.

**Read first**: [Threads, interrupts and waiting](../architecture.md#threads-interrupts-and-waiting) and [Locks](../architecture.md#locks). The prototype: `git show prototype-2:src/nucleus/threads.npk` and `floor_switch` in its `boot.asm`.

### M3.1 Threads

**After** M1.7, M1.11, M2.7, M2.11, M2.24

**Files** `src/nucleus/threads.npk`, `src/floor/x86_64/entry.asm`, `src/kernel/job.npk`, `tests/kernel/threads_test.npk`

**Do** A thread has a stack in an area: 32 KiB, 8 KiB below it for code without a stack check, and the guard page. `floor_switch(save, to, limit)` keeps rbx, rbp and r12 to r15 on the old stack and goes on with the new one. Everything that says who is running changes together, with interrupts off:

- the running thread, the stack pointer, the limit word and the bounds for the [fault unwinder](../../src/nucleus/unwind.npk),
- the pointer to the list of held locks and any [reserved allocation](02-memory.md#m224-the-reserve-and-fallible-allocations) belonging to the thread,
- the top of the thread's stack, for system calls at `%gs:0x08` and for interrupts from a program in the task state,
- the compiler's error trail, 36 bytes, which belongs to the thread as well.

The last step, on the new stack, clears a word in the old thread that says "my stack is in use". Only after that may the old thread start again, and its stack be freed. With one processor this order is always kept. With several it isn't, and [M4.6](04-all-processors.md) counts on the word.

What a thread does is an object:

```nitpick
pub trait:Job = { func:run = NIL(Self->:self); };
```

`thread_start(name, move job)` puts it behind a `Kept`, and the first function of every thread calls `run`. An error that `run` returns is logged with its lines. Then the thread ends. The next thread frees its stack, because no thread can free the stack it stands on. `thread_join(@t)` waits for the end.

States: ready, running, waiting, ended. All changes of a state go through one function in the nucleus, which refuses impossible ones.

**Done when** 4,000 switches forced by the timer leave the sums and errors of four threads right; 10,000 threads that start and end leave no memory behind; a thread that uses up its stack stops the kernel with its name in the report.

**Must catch** the error trail left out of the switch.

**State** open

### M3.2 Taking turns

**After** M1.7, M3.1

**Files** `src/nucleus/schedule.npk`, `src/kernel/turns.npk`

**Do** One queue of ready threads, each runs for 4 ms at most. The timer's handler sets "a switch is due" at `%gs:0x28`. The switch happens where it is allowed: at the end of the interrupt if the interrupted thread has no reason not to be switched (the count at `%gs:0x20` is 0), else when the count goes back to 0. The interrupt first goes back to the thread's own stack and only then switches. The interrupt stack belongs to the processor, and the next interrupt writes over whatever a thread left there.

The idle thread runs when nobody else can: `sti; hlt` in one operation. It is never in the queue.

Who runs next is decided by safe code in `src/kernel/`, behind a small trait: `pick_next`, `became_ready`, `tick`. The nucleus asks and does the switch. If the answer is a thread that isn't ready, that is a panic, not a crash.

**Done when** three threads that never wait make progress to within 5% of each other over 2 seconds, and a kernel without work sleeps: `hlt` is reached, seen with `-d exec` or by the host's processor time.

**Must catch** a switch while a spin lock is held: another thread that wants the lock never gets it, and the test hangs.

**State** open

### M3.3 Waiting

**After** M2.10, M3.2

**Files** `src/kernel/wait.npk`, `tests/kernel/wait_test.npk`

**Do** The classic mistake is to look at a condition, find it false, and go to sleep just after the wake-up. So waiting has three steps, and the second one is the caller's:

```nitpick
Waiting:w = raw wait_begin(@f.readers);              // from now on a wake-up counts
while (!(raw has_data(f))) unbounded {               // ends when there is data, or by an error below
    relay wait_sleep(@w, deadline);
}
```

`Waiters` is a list behind a lock of level 9000. `Waiting` takes the thread off the list when it goes away. `wake_one` and `wake_all` can be called in interrupt handlers. `wait_sleep` fails with `TimedOut`, or with `Interrupted` when a signal waits for the thread, or a thread of the kernel is asked to stop.

Going to sleep while a spin lock is held stops the kernel with `SleepWithLock`, naming the lock's level.

A thread can wait on several lists at once. `poll` will need that.

**Done when** a queue with one place between two threads passes 1,000,000 numbers without losing one; a thread on two lists wakes from either; a wake-up between the look and the sleep isn't lost (the test puts a yield there); `SleepWithLock` is seen.

**Must catch** the condition checked before `wait_begin`: the test hangs, and the time limit says where.

**State** open

### M3.4 Locks that can be held while waiting

**After** M3.3

**Files** `src/kernel/sleep_lock.npk`, `tests/kernel/sleep_lock_test.npk`

**Do** `SleepLock<T>` with the same guard type as `Lock<T>`, levels 1 to 999, and the same check of the order. If the lock is taken, the thread waits its turn: first come, first served. Taking one while a spin lock is held stops the kernel.

`Once<T>` is a value that is made by the first one who needs it, while others wait. After that, reading costs one atomic load.

There is no lock for many readers. Tables that are read all the time are `Published<T>` ([M4.9](04-all-processors.md)), and M16 measures whether anything else needs one.

The guard lists are per thread, so they survive a switch.

**Done when** 20 threads increment a plain counter 100,000 times under the lock and the sum is right; each of them gets the lock at least once in any 20 turns; `Once` runs its maker exactly once with 20 threads.

**Must catch** a release that wakes nobody.

**State** open

### M3.5 What time it is

**After** M1.7, M1.13

**Files** `src/nucleus/clock.npk`, `src/kernel/time.npk`, `src/formats/calendar.npk`

**Read** Intel SDM volume 3B, "Time-Stamp Counter"; for KVM, the [description of its clock](https://docs.kernel.org/virt/kvm/x86/msr.html)

**Do** Time is counted by the processor's cycle counter. Its rate comes from `cpuid` leaf `0x15`, if none of its three numbers is 0, or from a hypervisor's leaf `0x40000010`, or by counting against timer 2 of the 8254 for 50 ms, three times, taking the middle one.

Some machines have no 8254, such as the second generation of Hyper-V ([M12.21](12-native-drivers.md)). So this wait, like every wait for an old device, has a limit, counted in cycles. Then the rate comes from leaf `0x16`, which is less exact. If that is missing, too, stop with a message that says so.

The processor should promise that this rate never changes (leaf `0x80000007`, bit 8 of `edx`). QEMU's own emulation doesn't, neither with `-cpu max` nor with `qemu64`. Without the promise, use the counter if the three measurements agree to 0.1%. If they don't, measure again, up to ten times, and then take the middle one. In both cases the log says so. [M4.8](04-all-processors.md) compares the counter with the HPET later, and changes over if it has to.

`Instant` is nanoseconds since boot: `(cycles - start) * factor >> shift`, computed with 128 bits so that nothing overflows. A clock never goes backwards, also when two processors compare: whoever reads a smaller value than the last one gets the last one.

The time of day is the time since boot plus an offset. At boot it comes from the battery-backed clock at ports `0x70` and `0x71`. Read it twice until both readings agree, and mind that its numbers can be binary or decimal-coded, and 12 or 24 hours. `calendar.npk` turns dates into seconds and back, for years 1601 to 9999, with host tests.

**Done when** one second by our clock is one second for the host to within 0.1% (compare time stamps on the serial port, by hand); a million readings never go backwards; the calendar agrees with Python's for 100,000 random dates.

**Must catch** a factor that overflows after some hours: the test sets the counter's start far into the past; a wait for the 8254 that never ends (`-machine q35,pit=off`).

**State** open

### M3.6 The processor's own interrupt controller and timer

**After** M2.7, M3.2, M3.5

**Files** `src/nucleus/apic.npk`, `src/kernel/time.npk`

**Read** Intel SDM volume 3A, "Advanced Programmable Interrupt Controller"

**Do** Turn on the local APIC: through MSRs from `0x800` on if the processor has `x2apic`, else through its registers at the address in MSR `0x1b`, mapped uncached. Spurious vector `0xff`, error vector `0xfe`, both with handlers that count. "End of interrupt" is register `0x0b0`, or MSR `0x80b`.

The timer interrupts once at a given time. With `tsc_deadline_timer`: mode 2 in register `0x320`, then the cycle count in MSR `0x6e0`, with `mfence; lfence` in front of it. Without it: count down from a start value, whose rate is measured against the clock of M3.5.

`timer_set(instant)` sets the one next interrupt. The 8254 is stopped, and the old controller stays masked.

**Done when** the tick of M3.2 comes from here, both ways (`clearcpuid=tsc_deadline_timer`), and 1,000 interrupts set to random times between 10 µs and 10 ms come after that time and, on an idle machine with KVM, less than 100 µs late.

**Must catch** a time in the past: the interrupt has to come at once, not never.

**State** open

### M3.7 Timers

**After** M2.15, M3.3, M3.6

**Files** `src/kernel/timers.npk`, `tests/kernel/timers_test.npk`

**Do** Each processor has a `Tree` of timers by time, and sets its one interrupt for the first. Timers for the same moment share one entry of the tree, in the order in which they were started. `thread_sleep(until)` and the deadline of `wait_sleep` are built on it, but wake the thread directly, without a job.

`timer_start(@queue, instant, move job)` returns an owner. When that goes away, the job won't start any more. If it is running just then, it finishes, and it owns everything that it uses. Dropping the owner never waits, because it can happen in the job itself, in an interrupt, or under a lock that the job wants. `timer_stop(move t)` is for those who must know that the job is over. It waits, so it is refused in the job, in an interrupt and under a spin lock.

A timer can allow some slack. Then timers close to each other go off in one interrupt.

When nobody needs it there is no tick: the scheduler asks for an interrupt only if more than one thread is ready.

**Done when** 10,000 timers at random times run in order and none is lost; one that was stopped with `timer_stop` never runs afterwards, also if it was just about to; one that is dropped inside its own job, and one that is dropped under a lock that the job wants, end without a deadlock; an idle kernel gets fewer than 10 interrupts per second.

**Must catch** a new earliest timer that doesn't set the interrupt again.

**State** open

### M3.8 The fair scheduler

**After** M3.7

**Files** `src/kernel/{fair,schedule}.npk`, `src/structures/tree.npk`, `tests/host/fair.npk`

**Read** Stoica and Abdel-Wahab, "Earliest Eligible Virtual Deadline First", 1995. Not Linux's source.

**Do** Each thread has a weight. Virtual time runs slower the more weight is ready. A thread is *eligible* if it got no more than its share so far. Among those the one with the earliest virtual deadline runs, which is its eligible time plus its request divided by its weight. A thread that waited keeps its lag, but not more than one request.

- Weights: nice 0 is 1,024, and each step of nice is a factor of 1.25. This is documented behaviour that programs rely on. Compute the table; don't copy one.
- A request is 3 ms unless a program asked for something else (`sched_setattr`).
- Everything is integer arithmetic in 128 bits, with a base that moves along, so that it is right after years.
- The ready threads are in a tree by virtual deadline; those with the same deadline are in the order of their numbers. Each node also keeps the earliest eligible time below it. So "the first deadline among the eligible" takes a few steps even with 10,000 threads.

The algorithm is a pure structure without threads or clocks: "thread 7 became ready at time t", "who is next?". So the host test can simulate hours in a second.

**Done when** the simulation shows shares to within 1% of the weights for 2 to 100 threads that wait and come back at random; no thread ever lags more than one request plus the largest one; a thread that woke up runs within one request if it has lag; and the same mix inside the kernel is within 5%.

**Must catch** lag that is thrown away when a thread waits: a thread that sleeps often gets less than its share.

**State** open

### M3.9 Classes that go first

**After** M3.4, M3.8

**Files** `src/kernel/{realtime,schedule}.npk`

**Do** Linux's other classes, in this order before the fair one: deadline (runtime, deadline, period; admitted only if the sum fits, with 95% as the limit), then FIFO and round robin with priorities 99 to 1 and 100 ms per turn. Batch and idle are no classes of their own. They belong to the fair one: a batch thread has its normal weight, but never interrupts another when it wakes up, and an idle one has the weight 3.

Real-time threads together get at most 950 ms of each second, so that a runaway doesn't lock up the machine. Threads for interrupts are FIFO with priority 50.

A lock can hold up a more important thread. `SleepLock` lends the waiter's priority to the holder, through a chain of up to 32 of them.

**Done when** simulations and kernel tests show each rule: order, round robin, the 95%, admission refused, a batch thread and an ordinary one that share the processor evenly, and the classic three-thread inversion solved.

**Must catch** lending that isn't taken back.

**State** open

### M3.10 Work for later

**After** M3.4, M3.7

**Files** `src/kernel/later.npk`, `src/nucleus/ref.npk`

**Do** `later(queue, move job)` gives a job to a thread of the kernel. There are queues for short work, for work that waits for disks, and any part of the kernel can make its own. A queue starts another thread when all of its threads wait, up to 32. `later_at(instant, …)`. `queue_flush` waits until everything that was there is done.

**Endings.** `Ending` is a token whose job runs when the object that has it dies ([the end of an object](../architecture.md#owners)). If a program's thread was the last owner, the job goes on that thread's own list, which is worked off before it returns to its program. So a closed pipe is really closed when `close` returns. Otherwise a queue takes it.

Two things from M2 now get their thread, too: areas that wait to be unmapped ([M2.9](02-memory.md)), and objects whose last owner went away in an interrupt ([M2.11](02-memory.md)).

**Done when** jobs run in the order they were given if the queue has one thread; a job that gives another one works; an object with an ending that dies in an interrupt handler, under a lock, and at the end of a thread has its job run exactly once each time.

**Must catch** `queue_flush` that doesn't wait for a job that is running.

**State** open

### M3.11 Interrupts as threads

**After** M3.9, M3.10

**Files** `src/kernel/interrupts.npk`

**Do** `interrupt_serve(line, name, move handler)` makes a thread that waits for the line. The short part in the nucleus only tells the controller "seen", masks the line if it stays active until the device is served, and wakes the thread. The handler's `run` serves the device, then the line is unmasked. The owner that comes back ends all that when it goes away. The line is masked at once. The rest has to wait for the handler, so a thread of the kernel does it: the interrupt's thread ends, then the vector is free. `interrupt_stop(move i)` does the same and returns when it is over. A driver calls it before it gives back what the handler uses.

Lines can be shared: each handler says whether the interrupt was its device's. If nobody wants an interrupt 100,000 times in a row, the line is masked and the log says so.

**Done when** the serial port receives by interrupt, 100,000 bytes from the host arrive complete at `-O0`; a line that nobody serves is masked; handlers come and go while interrupts arrive.

**Must catch** a line that is unmasked before the device was served: the handler runs again and again.

**State** open

### M3.12 Noticing that something hangs

**After** M1.14, M3.7

**Files** `src/kernel/watch.npk`

**Do** Two guards, each with a sentence in the log and the frames of the thread it is about:

- A processor that hasn't switched or been idle for 10 seconds although a switch was due. The timer's interrupt notices.
- A thread that waits for more than 120 seconds in a wait that signals can't end.

A third one is for a processor that doesn't even take interrupts. Another processor has to notice that ([M4.4](04-all-processors.md)).

`panic=N` restarts the machine after a panic: by the keyboard controller (`0xfe` to port `0x64`), or, if that does nothing, by a triple fault. [M4.1](04-all-processors.md) puts ACPI's reset register in front of both.

The key combination on the console and `/proc/sysrq-trigger` come with M7. The functions behind them are written here: list of all threads with their state and frames, memory, timers.

**Done when** each guard fires in a test that provokes it, names the right thread, and doesn't fire in a test with much work.

**Must catch** a watch that is reset by the thread that hangs.

**State** open

### M3.13 All together, for a minute

**After** M2.12, M3.11, M3.12

**Files** `tests/kernel/torture.npk`, `tests/boot/cases.toml`

**Do** A test that mixes everything at random, from a seed on the command line: 100 threads that take sleeping and spin locks in order, wait with deadlines, start and end threads, allocate and drop shared objects, set timers, give jobs, while interrupts arrive. Each keeps a model of what must be true. It runs 5 seconds in CI and as long as wanted by hand, and prints its seed first. With QEMU's `-icount` a run can be repeated exactly.

**Done when** it passes 20 seeds at both levels, for a minute each, by hand.

**Must catch** each planted fault of this milestone that isn't caught by its own test in every run; note how many runs it takes.

**State** open
