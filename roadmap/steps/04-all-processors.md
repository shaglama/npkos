# M4: All processors

npkos uses every processor of the machine. This comes before programs do, because adding it later means looking at every line again.

**Ends with**: the torture test of M3 on 1, 2, 4 and 64 processors, and a table of how much faster a job gets with more of them.

**Read first**: [Locks](../architecture.md#locks); in Intel's manual, volume 3A, "Multiple-Processor Management". On x86-64 a store can become visible to others later than a load that comes after it in the program. Nitpick's atomics are sequentially consistent, so they prevent that. Plain variables that two processors use are a mistake, always.

### M4.1 The firmware's tables

**After** M1.11, M2.7, M2.28

**Files** `src/formats/acpi.npk`, `src/kernel/firmware.npk`, `tests/host/acpi_test.npk`, `tests/data/acpi/`

**Read** the [ACPI specification](https://uefi.org/specs/ACPI/6.5/), chapter 5

**Do** Use the root pointer address saved from the start record at +32 by [M2.16](02-memory.md). If it is 0, look for `RSD PTR ` from `0xe0000` to `0xfffff`, at multiples of 16. Read everything with `firmware_copy` ([M2.28](02-memory.md#m228-device-mappings-and-firmware-reads)).

The root pointer has 20 bytes: a signature, a checksum over them, the revision at +15 and the address of the RSDT at +16. Revision 0, which QEMU gives, ends there. Only from revision 2 on there is more: a length at +20, the address of the XSDT at +24, and a second checksum over all of it. Prefer the XSDT if there is one.

Check the 36-byte description header and declared length. Log a checksum warning for an otherwise complete table and keep it available.

Keep the input sizes bounded by caller storage. Reject a bad root pointer checksum. Require the correct directory signature, whole entries of the right width and a complete table before following its addresses. Only the nucleus can decide which physical spans are firmware.

Directory discovery and the table decoders have separate failure cases and tests. [M4.11](#m411-processors-and-interrupt-wiring) keeps the four-processor listing and the zero-length entry fault. M4.12 through M4.14 cover the other tables. Keep the original fixture requirement across the split. Store tables from several QEMU configurations and real machines, and test every truncation of every file.

`DMAR` and `IVRS` come with [M13.1](13-linux-drivers.md). The code in ACPI's own language, AML, comes with [M18.2](18-real-machines.md).

**Done when** host tests check every truncated prefix of the root pointer and directory fixtures, including both pointer widths. Boot Q35 using the saved pointer and the BIOS search, and find the same interrupt controller table through both.

**Must catch** requesting 36 bytes of a revision-zero root pointer. Also try a partial directory entry and a table with a zero length.

**State** done (#84)

**As built** The [reader](../../src/kernel/firmware.npk) copies the 20-byte prefix, the length if present and the full extended record only when it fits. The [decoder](../../src/formats/acpi.npk) rejects malformed extents and partial directory entries. It retains all address bits even though Q35 currently admits only low firmware. A checksum warning preserves a complete description table. A bad root pointer checksum prevents following it.

The [host tests](../../tests/host/acpi_test.npk) caught a 36-byte first read, a partial final entry and acceptance of a zero length. All three faults were removed. The [guest tests](../../tests/kernel/areas_test.npk) compare the PVH and BIOS paths through the interrupt table and check an absent directory. See the [captures and frame inventory](../../research/2027-01-01-acpi.md). Normal boot still runs on one processor.

### M4.2 Interrupt lines and vectors

**After** M3.33, M4.11

**Files** `src/nucleus/{ioapic,vectors}.npk`, `src/kernel/interrupts.npk`

**Read** Intel 82093AA data sheet; Intel SDM volume 3A, "Message Signalled Interrupts"

**Do** Vectors `0x30` to `0xef` are given out per processor. A vector has an owner: the token that ends in `interrupt_serve`'s result. Vectors from `0xf0` on are for the kernel's own messages, the timer, errors and the spurious one.

The I/O controller has an index register at +0 and a data register at +`0x10`. Its registers `0x10 + 2n` and `0x11 + 2n` route line n: vector, delivery, polarity (bit 13), trigger (bit 15), mask (bit 16), and the processor in the upper word. Old ISA lines go through the overrides; line 0 is usually line 2 there. Lines that are triggered by level are masked until the thread has served them.

For messages, a device writes `vector` to the address `0xfee00000 + (processor << 12)`. `vector_message(v)` gives both numbers to the nucleus's PCI code only. The field for the processor has 8 bits, here and in the I/O controller. So only processors with a number up to 254 can be reached until interrupts are remapped ([M13.1](13-linux-drivers.md)). A line for any other one is refused.

A line can move to another processor while it is in use.

**Done when** the serial port and the keyboard controller interrupt through this path with one and with four processors; moving a line back and forth 1,000 times loses no byte.

**Must catch** a wrong polarity for a line with an override.

**State** open

### M4.3 Starting the others

**After** M3.28, M4.2

**Files** `src/floor/x86_64/start_other.asm`, `src/nucleus/processors.npk`

**Read** Intel SDM volume 3A, "MP Initialization Protocol"

**Do** A processor that starts is in 16-bit mode at an address below 1 MiB that is a multiple of 4 KiB. Copy `start_other.asm` there: it loads a small descriptor table, turns on protection, then long mode.

The final page tables have nothing at low addresses, so with them the processor would lose the ground under its feet in the moment when paging goes on. It needs a root of its own for the start. This one maps the start page at its low address, and the kernel. It has to lie below 4 GiB, because code of 32 bits can't load a longer address: take it from the `low` zone. Then the processor jumps to the high half and loads the final root. There it finds what the first processor has prepared: its own block, its stack, and a descriptor table with its own task state.

The sequence for each: INIT, 10 ms, start message with the page's number, 200 µs, once more. With x2APIC both go to MSR `0x830`, else to registers `0x310` and `0x300`. If a processor doesn't answer within 1 second, log it and go on without it. The start page and its tables stay reserved for good. A processor that comes too late finds a word that says so, and halts there.

Every processor sets its own control registers, page attributes, `syscall` registers, local controller and timer. Do it with the same function that the first one uses. Compare the features of each with the first one's table: if one is missing, the feature is off for all.

Before using any device mapping, apply the [boot processor's PAT policy](02-memory.md#m221-page-attribute-table) on the starting processor and check the result. Separate per-CPU setup from the one-time publication of that policy. Keep a processor offline if it cannot match the active memory types. A change to a policy already in use requires synchronization on every affected processor.

**Done when** boots with `-smp` 1, 2, 4 and 64 list all of them, and each runs a thread that says so; the same with 255, by hand with KVM; a boot in which one processor is held back for 2 seconds goes on without it.

**Must catch** a processor that skips one of the control registers: a check reads them on all processors and compares.

**State** open

### M4.4 Messages between processors

**After** M3.34, M4.3

**Files** `src/nucleus/messages.npk`, `src/kernel/panic.npk`

**Do** Three kinds: "look whether another thread should run" (vector `0xfd`), "run this" (`0xfc`), and "stop" as an NMI, because it must get through when interrupts are off.

`run_on(processors, move job, wait)` puts the job into a mailbox of each processor. It runs in the interrupt handler there, so it must be short. A processor that waits for an answer with interrupts off keeps serving its own mailbox. Otherwise two that wait for each other would wait forever.

The code that an NMI runs must not cause an exception. The `iretq` at the end of that exception would let the next NMI in, and it would write over the stack of the first one.

After a panic, the first processor that panics stops all others, waits up to 100 ms, and then prints. A second one that panics at the same time stops quietly.

This is also the place for the third guard of M3.12. Each processor counts its timer interrupts, and is made to have at least one in 2 seconds. Every 4 seconds it looks at the next processor's count. If that hasn't changed for 10 seconds, it sends an NMI, which prints the frames of the one that hangs, and stops the kernel.

**Done when** 100,000 messages from all to all arrive; two processors that send to each other with interrupts off both finish; a panic on processor 3 prints one report that isn't mixed with others, and says it was processor 3; a processor that loops with interrupts off is found, and the report has the loop's address.

**Must catch** the waiting processor that doesn't serve its mailbox.

**State** open

### M4.5 Removed pages, on all processors

**After** M2.6, M4.4

**Files** `src/nucleus/{tables,flush}.npk`, `tests/kernel/flush_test.npk`

**Do** `gather_finish` now has to reach every processor that may remember a translation. Kernel areas concern all of them. A program's pages concern those that have its root table loaded.

- Each root has a set of processors and a generation, a number that every gather counts up. A processor that loads a root first enters itself into the set, then reads the generation, and flushes if it isn't the one it saw last. The gather first counts the generation up and then reads the set. So one of the two always sees the other.
- Send one message for the whole gather. Up to 32 pages are flushed one by one, for more everything goes.
- Frames are given back only after all have answered.

A processor that is idle or runs a thread of the kernel can still have a program's root loaded. For removed pages it needn't be woken: it notes that it has to flush before it goes back to that program. But if a *table* is to be given back, it has to answer or to load the kernel's root first. A processor may read the tables that it has loaded at any time, even if no instruction asks for it. For the same reason, a root stays alive while any processor has it loaded.

This must not be called with interrupts off or with a spin lock held. The nucleus checks that.

**Done when** a test on 4 processors maps, writes, removes and reuses frames while others read the same addresses: nobody ever sees the next owner's data; and with 100,000 rounds the count of messages shows that idle processors aren't bothered.

**Must catch** frames given back before the answers; a processor that reads the generation first and enters the set afterwards (the test makes it wait in between).

**State** open

### M4.6 A queue for each processor

**After** M3.30, M4.4

**Files** `src/kernel/{balance,schedule}.npk`, `tests/host/balance.npk`

**Do** Each processor schedules its own queue under its own lock. Where a thread goes when it wakes: to the processor it ran on last if that is idle, else to an idle one that shares its cache, else to an idle one anywhere, else it stays. A processor that has nothing to do takes work from the busiest one, half of the difference. Every 100 ms the least busy one looks whether the shares are fair over the whole machine.

A thread can be tied to a set of processors. Interrupt threads follow their line. The order of processors by shared caches comes from `cpuid` leaf 4 and `0x1f`.

Before dispatching a migrated thread, acquire the stack claim released by [M3.16](03-threads-and-time.md#m316-switching-stacks-voluntarily). This ensures the other processor has left the stack.

Decisions are pure functions over a table of numbers, with host tests; only the move itself needs both locks, taken with `lock_two`.

**Done when** 8 equal threads on 4 processors get within 5% of the same time in 2 seconds; 5 threads on 4 processors get within 10%; a pinned thread never runs elsewhere; the torture test passes.

**Must catch** a thread that is in two queues at once: the nucleus's check of states finds it; a thread that starts on a second processor while the first still stands on its stack.

**State** open

### M4.7 Stocks for each processor

**After** M4.5

**Files** `src/nucleus/{frames,heap}.npk`

**Do** One lock for all frames and one for the heap would be the first thing that all processors fight over. So:

- Each processor has up to 128 single frames. It takes and gives them without a lock, 32 at a time from the common store.
- Each processor has one slab in use per size and kind, and only it takes blocks from there. The bitmap in the record is changed with atomic operations, so another processor can give a block back without a lock.
- A slab in use stays where it is, even when all of its blocks came back. One that isn't in use changes its list, or goes back to the frames, only under the heap's lock. Whoever gave back a block looks at the slab again after taking the lock, from its kind on: in between, somebody else may have done the same.

Interrupts are off for these few instructions, because a handler may allocate, too.

When memory is short, the stocks are given back, by a message to all.

**Done when** the model tests of frames and heap pass with 4 processors that give back each other's blocks; so does a test in which one processor gives back the last block of a slab while its owner takes from it, and while the stocks are given back; a pair of alloc and free costs the same on 1 and on 4 busy processors to within 20%, under KVM on a machine with enough real ones.

**Must catch** a stock that is changed with interrupts on: the test allocates in a timer handler; a slab that goes back to the frames while a processor uses it.

**State** open

### M4.8 One clock for all

**After** M3.39, M4.3, M4.13

**Files** `src/kernel/time.npk`, `src/nucleus/clock.npk`

**Do** The cycle counters of the processors should show the same. Check it: two processors take turns writing what they read, 100,000 times, and any value that goes backwards shows an offset. A small one is corrected by adding to each processor's start value. If it changes over time, the counter can't be used, and the HPET takes over. That also happens if a counter without a promise ([M3.5](03-threads-and-time.md)) and the HPET drift apart by more than 0.1%, compared each second in the first minute, and each minute afterwards.

The HPET's first register has the length of a tick in femtoseconds in its upper half, and in bit 13 whether the counter has 64 bits. The counter is at +`0xf0`, and bit 0 at +`0x10` starts it. With 32 bits and QEMU's 100 MHz it begins again after 43 seconds, so a timer reads it every 10 seconds and counts the upper half. A hypervisor's clock (KVM's, with its page of factors for each processor) is used if it says it is stable. If [M3.5](03-threads-and-time.md) had no exact source for the counter's rate, it is measured again here, against the HPET or the timer that `FACP` names, which counts 3,579,545 times a second.

**Done when** a test in which a thread reads the time on one processor and another one later on another never sees it go back, over 10 seconds on all pairs; and a boot with counters that QEMU sets apart is corrected or falls back.

**Must catch** a correction with the wrong sign.

**State** open

### M4.9 Values that are replaced as a whole

**After** M2.11, M4.6

**Files** `src/nucleus/published.npk`, `scripts/check-repo.py`, `tests/kernel/published_test.npk`, `tests/refuse/`

**Read** decision [D18](../decisions.md#d18-published-values-instead-of-read-copy-update-everywhere); Fraser, "Practical Lock-Freedom", 2004, on epochs

**Do** `Published<T>` holds one `T` that never changes. `seen(@p)` returns a guard `Seen<T>` that reads without a lock and without writing to shared memory. `publish(@p, move new)` replaces the value, and the old one goes away when nobody can be reading it any more.

- A reader first marks its processor with the current epoch, then comes a full barrier, and only then it loads the pointer. It may not wait or be switched while it has the guard. So the guard counts as a spin lock for the checks.
- Guards nest: a function that has one calls another that takes one, and an interrupt reads while the interrupted thread does. So a processor counts its guards, and its mark stays the one of the first until the last has ended. Count and mark are one word, which is written at once. If they were two, an interrupt in between could clear the mark that the thread has just set.
- The epoch moves on when every processor was seen without a guard, or marked with the current epoch. What was replaced two epochs ago is dropped, by a job.
- Writers use a lock of their own: take the lock, build the new value from the old one, publish.

`published_new`, `seen`, `value(@s)`, `publish`. The pointer from `value` is tied to the guard, like `data` of a lock; add its misuses to `tests/refuse/`.

**Done when** 3 processors read a table of 1,000 entries that a fourth replaces 100,000 times, and each reader always sees one complete version; memory stays bounded; reading costs less than 40 cycles at `-O2`.

**Must catch** a value dropped one epoch too early, a second guard that sets the mark anew, and an interrupt between the count and the mark. With `poison` the reader sees `0xdd`.

**State** open

### M4.10 All together on all processors

**After** M3.13, M4.7, M4.8, M4.9, M4.12, M4.14

**Files** `tests/kernel/torture.npk`, `research/`

**Do** Extend M3.13's test: processors that give work to each other, areas that come and go, published tables, messages, pinned threads. Run it with 1, 2, 3, 4 and 64 processors, and more virtual ones than real ones, because then a processor can stop anywhere for milliseconds. That finds what a quiet machine hides.

Measure how a job that is divided among 1 to 16 processors gets faster, and write it down with the machine and the date.

**Done when** 50 seeds pass at both levels, by hand, and the 5-second form is in CI with 4 processors and `thread=multi`.

**Must catch** the planted faults of this milestone; note how many runs each takes.

**State** open

### M4.11 Processors and interrupt wiring

**After** M4.1

**Files** `src/formats/madt.npk`, `src/kernel/firmware.npk`, `tests/host/madt_test.npk`, `tests/data/acpi/`

**Read** [ACPI chapter 5](https://uefi.org/specs/ACPI/6.5/05_ACPI_Software_Programming_Model.html), Multiple APIC Description Table.

**Do** Decode the `APIC` table into plain values for processors (types 0 and 9), I/O controllers (1), interrupt source overrides (2), NMI sources and lines (3, 4 and 10) and the local controller address override (5). Keep disabled processors distinct. Validate each entry before advancing, skip unknown types by their declared length and reject conflicting identities. Keep partial results private on failure.

**Done when** host tests pass on root and interrupt controller tables from QEMU with several options and real machines, including every truncation of every file. A boot with `-smp 4,sockets=2` lists all four processors, the I/O controller and the overrides. Compare the listing with the captured table.

**Must catch** an entry of length zero that would leave the cursor in place and a truncated x2APIC ID.

**State** done (#85)

**As built** The [decoder](../../src/formats/madt.npk) publishes a count only after every record fits and all identities agree. It clears tentative items on failure. Disabled slots keep their place and cannot claim an ID. The [reader](../../src/kernel/firmware.npk) selects the first readable MADT. The I/O controller's input count and permission to map it belong to [M4.2](#m42-interrupt-lines-and-vectors).

Both builds caught zero progress, a truncated x2APIC ID and a partial result on failure. See the [Q35 listing and Lenovo records](../../research/2027-01-01-madt.md). The test kernel lists four CPUs on two sockets. Only the boot CPU runs code.

### M4.12 Fixed firmware registers

**After** M4.1, M3.23, M3.34

**Files** `src/formats/fadt.npk`, `src/kernel/firmware.npk`, `src/nucleus/rtc.npk`, `tests/data/acpi/`

**Do** Decode `FACP` into reset register and value, power ports, timer and optional `CENTURY` index at offset 108. Check the revision, length, flags, address space, width and device authorization before use. Keep the two-digit year window if the index is absent, zero, outside the supported CMOS bank or overlaps a time or control register. Include the century in both RTC samples. Try an authorized reset first on the panic path, retaining M3.34's fallbacks.

**Done when** test every prefix of QEMU and real firmware fixtures, a century rollover and reset with and without a usable register. Show the complete panic report before reset.

**Must catch** a short table exposing an absent register and a century index that acknowledges an RTC interrupt.

**State** open

### M4.13 Platform timer, configuration space and console

**After** M4.1

**Files** `src/formats/platform.npk`, `src/kernel/firmware.npk`, `tests/data/acpi/`

**Do** Parse `HPET`, `MCFG` and `SPCR` into timer, PCI configuration ranges and console descriptions. Validate register spaces, bus intervals, alignment and complete physical extents. Keep device authorization separate from parsing.

**Done when** host tests compare plain values on QEMU and real firmware fixtures and check every truncated file. Cover absent devices, multiple segments and a nonzero first bus.

**Must catch** overflowing the end of a configuration range or accepting a partial allocation record.

**State** done (#86)

**As built** [read_platform](../../src/kernel/firmware.npk) reuses a single scratch buffer for three independent descriptions. The [decoders](../../src/formats/platform.npk) check complete register banks and PCI ranges before returning plain values. Each PCI address includes the first bus offset. Overlapping allocations invalidate the list. The area tests use these descriptions without granting any new device access.

The [host tests](../../tests/host/platform_test.npk) check every shorter prefix of seven records and all 65,536 bus intervals at two physical widths. Both builds caught a range crossing the address limit and a partial allocation record. See the [captures and guest cases](../../research/2027-01-01-platform.md) for the supported timer and console layouts.

### M4.14 Processor and memory locality

**After** M4.11

**Files** `src/formats/locality.npk`, `src/kernel/firmware.npk`, `tests/data/acpi/`

**Do** Parse `SRAT` and `SLIT` into processor and memory affinities and locality distances. Match enabled processor identifiers to M4.11. Check nonempty physical ranges and prove the full distance matrix fits before indexing.

**Done when** exercise every prefix of QEMU and real firmware fixtures. Compare the decoded domains and distances with a guest started with several NUMA nodes. Keep a usable single-domain fallback.

**Must catch** accepting a wrapped matrix size or joining a disabled processor to an active domain.

**State** done (#87)

**As built** [The reader](../../src/kernel/firmware.npk) joins SRAT to enabled MADT processors by APIC ID. It falls back to one domain on missing or inconsistent affinity data. An unusable SLIT leaves the affinities intact. The [view](../../src/formats/locality.npk) borrows the affinity output and matrix bytes. Only the area test uses it.

Both builds caught a wrapped matrix size and an assignment to a disabled slot. The [captures and boots](../../research/2027-01-01-locality.md) include asymmetric distances and the fallback. Allocation policy belongs to [M16](16-performance.md).
