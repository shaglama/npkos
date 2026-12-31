# M4: All processors

npkos uses every processor of the machine. This comes before programs do, because adding it later means looking at every line again.

**Ends with**: the torture test of M3 on 1, 2, 4 and 64 processors, and a table of how much faster a job gets with more of them.

**Read first**: [Locks](../architecture.md#locks); in Intel's manual, volume 3A, "Multiple-Processor Management". On x86-64 a store can become visible to others later than a load that comes after it in the program. Nitpick's atomics are sequentially consistent, so they prevent that. Plain variables that two processors use are a mistake, always.

### M4.1 The firmware's tables

**After** M2.7, M1.11

**Files** `src/formats/acpi.npk`, `src/kernel/firmware.npk`, `tests/host/acpi.npk`, `tests/data/acpi/`

**Read** the [ACPI specification](https://uefi.org/specs/ACPI/6.5/), chapter 5

**Do** The start info has the address of the root pointer at +32. Check its signature, both checksums and the revision, and go on to the XSDT, or to the RSDT if there is none. Each table has a header of 36 bytes with its length and a checksum. A table with a wrong checksum is used, but logged: firmware is like that.

Parse into plain values:

- `APIC`: processors (types 0 and 9), I/O controllers (1), overrides of old interrupt lines (2), NMI lines (4 and 10), another address of the local controller (5),
- `FACP`: the reset register and its value, the ports for power, the timer,
- `HPET`, `MCFG` (where the PCI configuration is), `SPCR` (which serial port is the console), `SRAT` and `SLIT` (which memory is near which processor).

`DMAR` and `IVRS` come with [M13.1](13-linux-drivers.md). The code in ACPI's own language, AML, comes with [M18.4](18-real-machines.md).

Tests use tables from QEMU with several options and from real machines, stored as files, and each file cut off after every byte.

**Done when** host tests pass on all files, and a boot with `-smp 4,sockets=2` lists the four processors, the I/O controller and the overrides.

**Must catch** an entry of length 0: a parser that adds it to its position never ends.

**State** open

### M4.2 Interrupt lines and vectors

**After** M4.1, M3.11

**Files** `src/nucleus/{ioapic,vectors}.npk`, `src/kernel/interrupts.npk`

**Read** Intel 82093AA data sheet; Intel SDM volume 3A, "Message Signalled Interrupts"

**Do** Vectors `0x30` to `0xef` are given out per processor. A vector has an owner: the token that ends in `interrupt_serve`'s result. Vectors from `0xf0` on are for the kernel's own messages, the timer, errors and the spurious one.

The I/O controller has an index register at +0 and a data register at +`0x10`. Its registers `0x10 + 2n` and `0x11 + 2n` route line n: vector, delivery, polarity (bit 13), trigger (bit 15), mask (bit 16), and the processor in the upper word. Old ISA lines go through the overrides; line 0 is usually line 2 there. Lines that are triggered by level are masked until the thread has served them.

For messages, a device writes `vector` to the address `0xfee00000 + (processor << 12)`. `vector_message(v)` gives both numbers to the nucleus's PCI code only.

A line can move to another processor while it is in use.

**Done when** the serial port and the keyboard controller interrupt through this path with one and with four processors; moving a line back and forth 1,000 times loses no byte.

**Must catch** a wrong polarity for a line with an override.

**State** open

### M4.3 Starting the others

**After** M4.2, M3.8

**Files** `src/floor/x86_64/start_other.asm`, `src/nucleus/processors.npk`

**Read** Intel SDM volume 3A, "MP Initialization Protocol"

**Do** A processor that starts is in 16-bit mode at an address below 1 MiB that is a multiple of 4 KiB. Copy `start_other.asm` there: it loads a small descriptor table, turns on protection, then long mode with the kernel's page tables. The root table's address must fit in 32 bits, so take it from the `low` zone. Then it jumps to the high half, and there finds its own block, its stack and its task state, which the first processor has prepared.

The sequence for each: INIT, 10 ms, start message with the page's number, 200 µs, once more. With x2APIC both go to MSR `0x830`, else to registers `0x310` and `0x300`. If a processor doesn't answer within 1 second, log it and go on without it.

Every processor sets its own control registers, page attributes, `syscall` registers, local controller and timer. Do it with the same function that the first one uses. Compare the features of each with the first one's table: if one is missing, the feature is off for all.

**Done when** boots with `-smp` 1, 2, 4, 64 and 255 list all of them, and each runs a thread that says so.

**Must catch** a processor that skips one of the control registers: a check reads them on all processors and compares.

**State** open

### M4.4 Messages between processors

**After** M4.3

**Files** `src/nucleus/messages.npk`, `src/kernel/panic.npk`

**Do** Three kinds: "look whether another thread should run" (vector `0xfd`), "run this" (`0xfc`), and "stop" as an NMI, because it must get through when interrupts are off.

`run_on(processors, move job, wait)` puts the job into a mailbox of each processor. It runs in the interrupt handler there, so it must be short. A processor that waits for an answer with interrupts off keeps serving its own mailbox. Otherwise two that wait for each other would wait forever.

After a panic, the first processor that panics stops all others, waits up to 100 ms, and then prints. A second one that panics at the same time stops quietly.

**Done when** 100,000 messages from all to all arrive; two processors that send to each other with interrupts off both finish; a panic on processor 3 prints one report that isn't mixed with others, and says it was processor 3.

**Must catch** the waiting processor that doesn't serve its mailbox.

**State** open

### M4.5 Removed pages, on all processors

**After** M4.4, M2.6

**Files** `src/nucleus/{tables,flush}.npk`, `tests/kernel/flush_test.npk`

**Do** `gather_finish` now has to reach every processor that may remember a translation. Each root table knows the processors that use it. Kernel areas concern all of them. Send one message for the whole gather; up to 32 pages are flushed one by one, for more everything goes. Frames are given back only after all have answered.

A processor that is idle or only runs threads of the kernel needn't be woken for a program's pages: it notes that it has to flush before it uses that root again.

This must not be called with interrupts off or with a spin lock held. The nucleus checks that.

**Done when** a test on 4 processors maps, writes, removes and reuses frames while others read the same addresses: nobody ever sees the next owner's data; and with 100,000 rounds the count of messages shows that idle processors aren't bothered.

**Must catch** frames given back before the answers.

**State** open

### M4.6 A queue for each processor

**After** M4.4, M3.9

**Files** `src/kernel/{balance,schedule}.npk`, `tests/host/balance.npk`

**Do** Each processor schedules its own queue under its own lock. Where a thread goes when it wakes: to the processor it ran on last if that is idle, else to an idle one that shares its cache, else to an idle one anywhere, else it stays. A processor that has nothing to do takes work from the busiest one, half of the difference. Every 100 ms the least busy one looks whether the shares are fair over the whole machine.

A thread can be tied to a set of processors. Interrupt threads follow their line. The order of processors by shared caches comes from `cpuid` leaf 4 and `0x1f`.

Decisions are pure functions over a table of numbers, with host tests; only the move itself needs both locks, taken with `lock_two`.

**Done when** 8 equal threads on 4 processors get within 5% of the same time in 2 seconds; 5 threads on 4 processors get within 10%; a pinned thread never runs elsewhere; the torture test passes.

**Must catch** a thread that is in two queues at once: the nucleus's check of states finds it.

**State** open

### M4.7 Stocks for each processor

**After** M4.5

**Files** `src/nucleus/{frames,heap}.npk`

**Do** One lock for all frames and one for the heap would be the first thing that all processors fight over. So:

- Each processor has up to 128 single frames. It takes and gives them without a lock, 32 at a time from the common store.
- Each processor has one slab in use per size and kind. The bitmap in the record is changed with atomic operations, so another processor can give a block back without a lock.

Interrupts are off for these few instructions, because a handler may allocate, too.

When memory is short, the stocks are given back, by a message to all.

**Done when** the model tests of frames and heap pass with 4 processors that give back each other's blocks; a pair of alloc and free costs the same on 1 and on 4 busy processors to within 20%, under KVM on a machine with enough real ones.

**Must catch** a stock that is changed with interrupts on: the test allocates in a timer handler.

**State** open

### M4.8 Locks that many want

**After** M4.6

**Files** `src/nucleus/{spin,lock}.npk`, `tests/speed/locks.npk`

**Read** Mellor-Crummey and Scott, "Algorithms for Scalable Synchronization", 1991

**Do** With a simple word, the processor that is closest to the memory gets the lock again and again. Use a queue lock: each waiter spins on its own word, and the holder passes the lock on. The entry in the list of held locks is the natural place for that word. The case without a fight must stay as fast as before.

Measure both on the same machine and write the result into `research/`. If nothing in the kernel ever has more than 4 waiters, a ticket lock is simpler and good enough. Decide by the numbers.

**Done when** 16 threads on 8 processors get the lock equally often to within 10%, and no test got slower.

**Must catch** a waiter that is forgotten when two leave at the same time.

**State** open

### M4.9 One clock for all

**After** M4.3, M3.5

**Files** `src/kernel/time.npk`, `src/nucleus/clock.npk`

**Do** The cycle counters of the processors should show the same. Check it: two processors take turns writing what they read, 100,000 times, and any value that goes backwards shows an offset. A small one is corrected by adding to each processor's start value. If it changes over time, the counter can't be used, and the HPET takes over. A hypervisor's clock (KVM's, with its page of factors for each processor) is used if it says it is stable.

**Done when** a test in which a thread reads the time on one processor and another one later on another never sees it go back, over 10 seconds on all pairs; and a boot with counters that QEMU sets apart is corrected or falls back.

**Must catch** a correction with the wrong sign.

**State** open

### M4.10 Values that are replaced as a whole

**After** M4.6, M2.11

**Files** `src/nucleus/published.npk`, `scripts/check-repo.py`, `tests/kernel/published_test.npk`, `tests/refuse/`

**Read** decision [D18](../decisions.md#d18-published-values-instead-of-read-copy-update-everywhere); Fraser, "Practical Lock-Freedom", 2004, on epochs

**Do** `Published<T>` holds one `T` that never changes. `seen(@p)` returns a guard `Seen<T>` that reads without a lock and without writing to shared memory. `publish(@p, move new)` replaces the value, and the old one goes away when nobody can be reading it any more.

- A reader marks its processor with the current epoch, and may not wait or be switched while it has the guard. So the guard counts as a spin lock for the checks.
- The epoch moves on when every processor was seen without a guard, or in a newer epoch. What was replaced two epochs ago is dropped, by a job.
- Writers use a lock of their own: take the lock, build the new value from the old one, publish.

`published_new`, `seen`, `value(@s)`, `publish`. The pointer from `value` is tied to the guard, like `data` of a lock; add its misuses to `tests/refuse/`.

**Done when** 3 processors read a table of 1,000 entries that a fourth replaces 100,000 times, and each reader always sees one complete version; memory stays bounded; reading costs less than 40 cycles at `-O2`.

**Must catch** a value dropped one epoch too early. With `poison` the reader sees `0xdd`.

**State** open

### M4.11 All together on all processors

**After** M4.7, M4.8, M4.9, M4.10

**Files** `tests/kernel/torture.npk`, `research/`

**Do** Extend M3.13's test: processors that give work to each other, areas that come and go, published tables, messages, pinned threads. Run it with 1, 2, 3, 4 and 64 processors, and more virtual ones than real ones, because then a processor can stop anywhere for milliseconds. That finds what a quiet machine hides.

Measure how a job that is divided among 1 to 16 processors gets faster, and write it down with the machine and the date.

**Done when** 50 seeds pass at both levels, by hand, and the 5-second form is in CI with 4 processors and `thread=multi`.

**Must catch** the planted faults of this milestone; note how many runs each takes.

**State** open
