# npkos

[![CI](https://github.com/shaglama/npkos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shaglama/npkos/actions/workflows/ci.yml)

npkos is an operating system for x86-64, written in [Nitpick](https://github.com/alternative-intelligence-cp/nitpick). It is meant to run Linux programs as they are, with the same system calls and the same binary formats.

> **It has just begun.** Today npkos boots in QEMU through PVH, UEFI or the x86 boot protocol, writes to the serial port, and stops. It runs no programs yet.

## Why

- **To show what Nitpick can do.** Nitpick is a language for safety-critical systems. It checks every index, every addition and every stack frame, and a failed check goes to one handler that each program must have. A kernel is a hard place to keep those promises.
- **To put its tools to the test.** The kernel is compiled by `npkc`, assembled by [npkasm](https://github.com/shaglama/npkasm) and linked by [npkld](https://github.com/shaglama/npkld), all written in Nitpick. LLVM turns the compiler's output into machine code.
- **To be useful before it is complete.** A system that is compatible with Linux can run the programs that exist until there are ones written in Nitpick.

Safety and correctness come first, then speed.

## What works

A mistake in the kernel stops it with the error's name and the line. It never goes on with a wrong value. This is what the kernel says when a test makes it read past the end of an array:

```text
panic: OutOfBounds
  at traps.npk:20
```

A division by zero, an overflow and an error that nobody handled end the same way. A stack that runs full does too, but without a line. Each of these is [a test](tests/boot/cases.toml) that boots a kernel, with and without optimization.

At startup the kernel [copies the loader’s memory map, module descriptors and command lines](src/nucleus/boot.npk) into its own storage. The [boot record](src/formats/handoff.npk) keeps the number of copied entries separate from the physical space occupied by the loader’s tables. PVH, EFI and x86 setup populate the same record before the first allocation. A [boot test](tests/kernel/boot_test.npk) removes the low mapping before checking the saved data, including the address of a module beyond the first GiB.

OVMF starts the kernel from [`EFI/BOOT/BOOTX64.EFI`](src/floor/x86_64/efi/start.asm). The application checks its relocation and embedded ELF, saves the firmware inputs and prints `npkos EFI ready`. It then [copies the kernel](src/floor/x86_64/efi/kernel.inc), [leaves boot services](src/floor/x86_64/efi/exit.inc) and [switches to kernel page tables](src/floor/x86_64/efi/enter.inc). The kernel starts on its own stack and prints `npkos: Nitpick on the bare machine` on the serial port. The unsigned image has been tested in [QEMU with OVMF](research/2027-01-02-efi.md#kernel-entry). It needs four-level paging and room below 1 GiB for the application, workspace, kernel, temporary tables and any initramfs.

An [EFI test loader](tests/boot/efi/parent.asm) passes the command `quiet café=界 🗺`. The test overwrites the original buffer and sends the saved bytes to the [Nitpick decoder](src/formats/efi_options.npk) on the host. Its UTF-8 output must match the original command byte for byte.

[GRUB EFI and systemd-boot](research/2027-01-02-efi.md#efi-boot-managers) both start the ordinary EFI application under OVMF. GRUB uses `chainloader`. With systemd-boot the [Linux entry](tests/boot/loaders/linux.conf) delivers an initramfs through `LoadFile2`. The [EFI entry](tests/boot/loaders/efi.conf) passes the same command line with no archive. The kernel does not open a file named by an `initrd=` option.

The application also copies the system table, configuration entries and current graphics mode. In OVMF the [test caller](tests/boot/efi/return.asm) compares those copies with the live firmware data. The [table reader](src/formats/efi_tables.npk) chooses the ACPI root pointer and checks the framebuffer, including any padding at the end of each row. A machine without graphics can still use the firmware's serial console.

If the boot manager offers an initramfs through the [Linux EFI media path](https://docs.kernel.org/arch/x86/boot.html#pe-coff-entry-point), the [EFI loader](src/floor/x86_64/efi/initrd.inc) accepts up to 64 MiB and requires the two size replies to agree. It reserves the full pages through kernel startup and releases them on an early return to firmware. The [OVMF test manager](tests/boot/efi/parent.asm) supplies an archive and overwrites its source before returning. The test checks the loaded bytes and reclaims the same pages after cleanup.

An [OVMF test caller](tests/boot/efi/exit.asm) boots with a stable map and with an allocation between reading the map and submitting its key. The [host checks](scripts/efi_kernel.py) inspect the copy before entry and the kernel’s reservations after startup. They also check every temporary table entry and compare the archive in guest RAM with the original.

The [Nitpick EFI reader](src/formats/efi_boot.npk) runs on the kernel stack and on the host against the same guest records. It combines the accepted map, saved command, firmware tables and optional archive into the common boot record. The [test](scripts/efi_boot.py) checks every free range after reserving the live pages. The [map tests](scripts/check-efi-map.py) also replay [two saved OVMF captures](tests/data/efi/).

The [x86 setup image](src/floor/x86_64/setup/header.asm) has three entries. Under SeaBIOS, QEMU’s `-kernel` loader and a [test boot sector](tests/boot/setup/disk.asm) start in real mode. The [16-bit setup code](src/floor/x86_64/setup/real.asm) collects the BIOS memory map and switches to protected mode. A separate [test ROM](tests/boot/setup/loader.asm) enters directly in 32-bit protected mode or 64-bit long mode. All three load the kernel at 1 MiB and use the [same Nitpick decoder](src/formats/boot_params.npk) for the zero page. The 64-bit test puts that page at 4 GiB.

For [GRUB under SeaBIOS](research/2027-01-02-setup.md#checking-both-grub-commands), use `linux16` and `initrd16`. With the tested GRUB builds, `linux` and `initrd` enter the 32-bit payload directly with a missing boot signature. The kernel rejects that record before startup.

The [loader comparison](research/2027-01-02-handoffs.md) boots one kernel through PVH, setup and EFI. It checks each command and archive against the original inputs. The host uses each guest's memory map to predict where the kernel will put its first page tables and frame records.

A [host test](tests/host/placement_test.npk) checks where each linked kernel could fit in RAM. PVH starts the kernel at 1 MiB. The [loader test](tests/kernel/loader_test.npk) can continue in a checked copy of itself at 9 MiB plus one page. Its code keeps the same virtual addresses. The [host](scripts/loader.py) checks the copied bytes, page permissions and free frames. A write through the second mapping of the code triggers a page fault with a symbolic backtrace.

The kernel [reserves the memory in use at boot](src/formats/reservations.npk) and lists the whole frames that were free before the first allocation. In a 128 MiB guest a [test](tests/kernel/memory_test.npk) fills every free frame and checks that a module still contains every byte of the file QEMU loaded.

The [host tests](tests/data/memmap/README.md) also replay Linux firmware memory maps. They compare each region, ownership flag and free run with an independent calculation. The included map comes from a KVM guest.

The [early allocator](src/nucleus/early.npk) supplies zeroed 4 KiB frames for page tables and aligned 2 MiB blocks for the frame table. A [test kernel](tests/kernel/early_test.npk) starts with dirty memory, checks every byte it receives and runs the allocator to exhaustion.

The main kernel [changes page tables](src/nucleus/tables.npk) after checking the boot processor and every page of the image. This removes the low mapping and gives the allocator access to RAM above 1 GiB. Code is executable only at its linked address, and code and constants are read-only at both addresses. [Seven fault tests](tests/kernel/faults.asm) exercise these protections and a null pointer on the processor.

[A test kernel](tests/kernel/tables_test.npk) leaves the new tables inactive. After QEMU exits, [a separate walker](scripts/tables.py) reads the tables from guest memory and checks every entry against the loaded image and the Q35 memory map.

After switching, the kernel builds a [frame table](src/nucleus/frames.npk) with 32 bytes per frame. It skips empty 256 MiB ranges, accounts for the frames used to build the table itself, and closes the early allocator. A [host check](scripts/frames.py) compares every record against the Q35 memory map and the live page tables.

A [buddy allocator](src/nucleus/buddy.npk) splits and rejoins aligned blocks from 4 KiB to 4 MiB. It keeps the first 4 GiB available for devices with a limited address range by preferring higher memory for other requests. [The host model](scripts/buddy.py) checks 100,000 operations per test guest and the final free lists.

An [owned page](src/nucleus/page.npk) starts as a zeroed block. Kernel code can borrow its bytes until it gives up the page. Moving the page into a `SharedPage` ends that access for good. The kernel can then copy bytes in or out, checking the whole range before touching any of them. A [test](tests/kernel/page_test.npk) keeps the last free frame through that move and checks that it becomes available again when the owner goes away.

The [slab allocator](src/nucleus/slabs.npk) divides a frame into equal blocks of 32 to 4,096 bytes. Two words in the frame record track which blocks are free. A [test kernel](tests/kernel/slabs_test.npk) checks all 14 sizes and four kinds of allocation.

The [kernel heap](src/nucleus/heap.npk) uses slabs for small blocks and accepts requests up to 4 MiB. When a run of consecutive frames is unavailable it maps separate frames into a guarded area. The [compiler interface](src/nucleus/runtime.npk) supports allocation, zeroed allocation, resizing and release, including automatic cleanup of trait objects.

After heap setup, the kernel can join strings, copy slices and format signed integers. The [build](scripts/toolchain.sh) extracts [three functions](src/floor/strings.txt) from the pinned Nitpick runtime and checks their imports and hashes. A [test kernel](tests/kernel/text_test.npk) moves a list of 257 owned strings and checks that all blocks return to the heap.

A [test kernel](tests/kernel/heap_test.npk) runs 200,000 operations twice, once against the allocator and once through the compiler. It also resizes a block to 1 MiB with every other frame held. The `poison` boot flag fills returned heap storage with `0xdd` before reuse.

The kernel keeps [a memory reserve](src/nucleus/reserve.npk) for small compiler allocations and shared objects. A caller can ask for a heap block in advance and get `NoMemory` if the request would use those frames. A [64 MiB guest](tests/kernel/reserve_test.npk) reaches that limit, then keeps 10,000 shared objects alive at once.

[Fallible lists and byte storage](src/nucleus/storage.npk) let kernel code handle a request that is too large or would exhaust memory. A failed growth leaves every list element in place. Byte storage starts zeroed and lends only the requested range, even when the allocator rounds up.

A [bit set](src/structures/bits.npk) and an [ID table](src/structures/ids.npk) run in the host tests. The table gives out the lowest free number at or above a requested minimum. If there is no room, the caller keeps the value. [The tests](tests/host/ids_test.npk) check that insertion and removal work without allocating.

An [ordered map](src/structures/tree.npk) finds neighboring keys and scans a range in order. Its B+ tree counts how many nodes an insertion needs before it moves a value. The [host tests](tests/host/tree_test.npk) compare a million operations with a sorted array and retry a root split after adding one node.

A [hash table](src/structures/table.npk) lets callers check every name with the same hash. A [host test](tests/host/table_test.npk) keeps eight such names and their owned lists through a resize. The [name hash](src/structures/siphash.npk) uses SipHash-2-4 with a key supplied by the caller.

A [fixed-capacity ring](src/structures/ring.npk) returns values in the order they arrived. A full ring leaves the value with its caller. A [kernel test](src/nucleus/container_probe.npk) moves one owned list through the ID table, ring, ordered map and hash table, reserving each block before the container grows.

The [thread table](src/structures/thread_state.npk) checks which thread can run next and when a stack is safe to reclaim. A [host test](tests/host/thread_state_test.npk) compares a million actions with a separate model and checks that a delayed wake cannot reach a new thread in the same slot. Normal boot still runs a single thread.

A [test kernel](tests/kernel/reserve_test.npk) alternates between two [thread contexts](src/nucleus/threads.npk) on the boot stack. Each has its own lock list and can reserve a heap block. The test asks for two blocks of the same size, allocates a third in an interrupt and verifies that each context gets the address it reserved.

Each new context gets a [guarded stack](src/nucleus/stacks.npk). A [test](tests/kernel/thread_stacks.npk) builds synthetic call frames on two stacks and checks the panic unwinder through the NMI gate. During the simulated switch either stack can be traced, and a frame on one cannot lead into the other.

A [test kernel](tests/kernel/threads_test.npk) switches from the boot stack to two workers and back. Each worker resumes with its own registers, interrupt setting, error trail and reserved heap block. Two more boots check that a stack overflow and a push into a guard page name the right worker.

The same kernel can give each worker a [job](src/kernel/job.npk). It checks that a rejected job never runs, that a worker drops its job once and that a returned error keeps both source lines in the log. A bounds check still stops the kernel and names the worker.

A worker can join a peer and take its result once. Dropping the [join handle](roadmap/patterns.md#a-join-handle) lets the worker finish independently. A test keeps the first error across 10,000 starts and reads it after both the stack and the thread slot have been reused. The [host](scripts/frames.py) checks the guest's memory after shutdown.

A [ready queue](src/kernel/turns.npk) lets workers take turns on the boot processor. A [test kernel](tests/kernel/turns_test.npk) rotates three workers, parks them and wakes them in reverse order. The test supplies time in nanoseconds to check the 4 ms boundary. A [timer test](tests/kernel/preempt_test.npk) switches between four busy workers 4,000 times on hardware interrupts. Each worker runs at the checked stack limit and verifies its sum, registers and error trail when it resumes.

A [thread group](src/nucleus/switching.npk) can reserve space for up to 100 workers on the boot processor. [Tests with 20 and 100 workers](src/nucleus/turns_probe.npk) fill the queue, park every worker on two lists and wake them in registration order. They reuse the last slot, fill all four wait links per context and check that the group returns its memory.

When a timer expires while a worker holds two guards, the other worker gets its turn as soon as the last guard releases its lock. With no ready worker, boot can sleep until an interrupt wakes one. The [measurement and trace](research/2027-01-01-preemption.md) cover three busy workers sharing one processor and two timer wakeups from `HLT`. These paths run in the test kernel.

Given a counter rate, the [clock arithmetic](src/formats/clock.npk) converts ticks to nanoseconds since boot and finds the first tick that reaches a deadline. A [test kernel](tests/kernel/scale_test.npk) changes the origin 3,000 times without losing a fraction of a tick. The boot processor checks the reported rate, reads the [KVM clock](research/2027-01-01-kvm-clock.md) when advertised and can measure the rate with [counter 2 of the 8254](research/2027-01-01-calibration.md). The [monotonic clock](src/nucleus/timekeeper.npk) starts at installation. A [test kernel](tests/kernel/clock_test.npk) makes a million reads under timer interrupts. The [measurements](research/2027-01-01-monotonic.md) compare a guest second with the host clock.

The [battery clock](research/2027-01-01-civil-time.md) supplies UTC at boot when two complete readings agree. A missing or invalid clock leaves wall time unavailable. Monotonic deadlines keep working. The [calendar](src/formats/calendar.npk) handles years 1601 through 9999. For the two digits on the device, the kernel currently assumes 1970 through 2069.

A worker waiting for a peer to finish can sleep until the result is ready. It [registers](roadmap/patterns.md#a-registered-wait) before checking the result, so a wake just before sleep still counts. A [test kernel](tests/kernel/wait_test.npk) forces an interrupt while the outgoing stack is still in use. It also sends one million consecutive numbers through a channel that holds just one.

A worker can [wait on up to four lists](roadmap/patterns.md#several-wait-lists). A wake, interruption, timeout or cancellation can win the wait once. The [test](src/nucleus/wait_race.npk) delivers the competing events from an interrupt and retries old notifications against new waits. Timeout and pending signal inputs are synthetic.

Workers can [initialize a shared value once](roadmap/patterns.md#initializing-once). One worker builds the value while the others sleep. If it returns an error, a waiting worker can try again. A [test kernel](tests/kernel/once_test.npk) pauses the worker between two writes and checks that all twenty readers see the complete pair.

[A second root](src/nucleus/edits.npk) can share the kernel mappings and keep its own lower half. [A test kernel](tests/kernel/table_test.npk) makes 50,000 changes to an inactive root, compares them to an array and gives back every private table. The processor stays on the kernel root throughout.

[A live test](tests/kernel/flush_test.npk) switches to a private root and repeats the 50,000 edits. It reads through the new mappings and checks that a removed page faults and a page made read-only refuses a write. The kernel holds removed pages and empty tables until the processor has invalidated the old translations.

[Guarded kernel areas](src/nucleus/areas.npk) give a stack or a large table consecutive virtual pages even when the physical frames are scattered. The [test kernel](tests/kernel/areas_test.npk) checks that reads past either end fault, fills an entire region with unbacked device reservations and recovers every frame after 10,000 allocations and releases.

A [test kernel](tests/kernel/hold_test.npk) gives each area a Nitpick owner. When a function returns or passes an error to its caller, the compiler releases the owner's area. This also works for a list of 200 owners. The boot processor can release these [holds](src/nucleus/hold.npk) from a nested device interrupt or while holding a spin lock.

[The area registry](src/nucleus/areas.npk) queues the work until the last interrupt and spin lock have ended and the kernel page table is active. Eight single-page areas can share the flush that the switch already needs. A test checks the frame records immediately after invalidation, before the allocator can reclaim them.

The kernel [identifies the boot processor](src/nucleus/cpu.npk) and checks six required features. Try `scripts/run.sh clearcpuid=nx` to see the diagnostic for a missing feature. [The comparison with Linux](research/2026-12-31-processor.md) covers the processor identity, address sizes and [27 named features](research/2027-01-01-local-apic.md#guest-checks).

If the processor supports a [page attribute table](src/nucleus/pat.npk), the kernel sets up write-back, write-combining and uncached selectors before switching page tables. With `clearcpuid=pat` it skips the register and refuses write-combining. All current RAM mappings use the same write-back selector.

The [area tests](src/nucleus/external_probe.npk) map QEMU's display memory twice and check that both addresses show the same byte. A conflicting cache setting is refused even if the two ranges share only part of a page. The tests also find and checksum the ACPI root table using [temporary read-only mappings](src/nucleus/firmware.npk).

The [ACPI reader](src/kernel/firmware.npk) follows the loader's root pointer or scans the BIOS when none was supplied. [Guest tests](research/2027-01-01-acpi.md) find the same interrupt controller table both ways, including on a four-processor guest with two sockets. The [MADT test](research/2027-01-01-madt.md) lists the four processors, the I/O APIC, the five ISA interrupt overrides and the NMI line. The kernel still runs on the boot processor alone.

The [platform tests](research/2027-01-01-platform.md) read the high precision event timer, PCI configuration ranges and serial console settings from firmware. They check the descriptions against Q35 guests and captured Lenovo and Sun records. Discovering a device leaves it untouched.

The [USB reader](src/formats/usb.npk) checks copied device and configuration descriptors. [Host tests](scripts/check-usb.py) select one alternate setting at a time and check which endpoints it exposes. The [pipe tests](scripts/check-usb-pipes.py) check packet sizes, service intervals and SuperSpeed companions at the negotiated speed. The [string tests](scripts/check-usb-strings.py) check language IDs and conversion from UTF-16LE to UTF-8. The kernel does not yet enumerate USB devices.

A [two-node guest](research/2027-01-01-locality.md) checks which memory is near each processor and how far apart the nodes are in each direction. A second guest without locality tables uses one domain. These tests leave the allocator and scheduler unchanged.

The first processor has all 256 interrupt gates. A test takes a breakpoint and resumes the interrupted code with its registers and error trail intact. On an unexpected exception the [panic report](src/kernel/exceptions.npk) names the exception, explains its error code, and prints the saved registers. The [stack trace](src/kernel/symbols.npk) gives function names and offsets for up to 16 kernel addresses, followed by any source lines from the interrupted error trail. The kernel then stops with `MachineFault`.

Once the frame allocator is running, the boot processor [switches to six guarded stacks](src/nucleus/stacks.npk). A separate panic stack remains available. The [fault tests](tests/kernel/faults.asm) push past the ends of the normal and device interrupt stacks and check the reported stack name and registers.

A [test kernel](tests/kernel/interrupt_stack.npk) enters device vectors with software interrupts. A 20 KiB handler runs on the processor's own stack even when the interrupted code has only 16 KiB left. A 40 KiB handler stops with `StackExhausted`. The main kernel leaves devices masked.

The boot processor keeps separate [lists of held locks](src/nucleus/lock_context.npk) for boot code and device interrupts. Nested device interrupts share the handler's list. A [test kernel](tests/kernel/lock_lists.npk) marks entries to check that the right list survives each return.

The nucleus uses those entries for [spin lock guards](src/nucleus/lock.npk). The compiler releases a guard when its owner leaves scope, including on error. Each acquisition checks the level. Interrupts stay masked until the last guard that requires it ends. For two locks at one level, `lock_two` acquires the lower address first and gives the caller the values in argument order. A [test kernel](tests/kernel/lock_test.npk) checks both argument orders and releases four single guards in all 24 orders.

A [sleeping guard](src/nucleus/sleep_lock.npk) lets a worker keep a lock while another worker runs. A worker can try once or wait for ownership. When a guard drops, the oldest waiting worker gets the lock before it becomes runnable. The [tests](src/nucleus/sleep_probe.npk) keep a protected pointer across a yield, an interrupt return and a wait. Twenty workers also take turns incrementing one ordinary counter. The test checks the order of all two million increments.

The [local APIC test](tests/kernel/apic_test.npk) sends the boot processor two interrupts. During each one it triggers a spurious interrupt and checks that the real request stays in service. The [guest results](research/2027-01-01-local-apic.md) cover memory-mapped xAPIC and x2APIC through processor registers. The [preemption test](tests/kernel/preempt_test.npk) can also start the local controller.

The [local timer](src/nucleus/apic_timer.npk) can interrupt the boot processor at a deadline. The test kernel cancels and replaces requests with an interrupt already pending, then checks 1,000 deadlines. The [KVM measurements](research/2027-01-01-local-timer.md) include deliveries later than the 100 µs target.

In the [handoff test](src/nucleus/preempt_probe.npk), three workers share the boot processor. The scheduler starts on IRQ0, then [moves the current turn](src/nucleus/scheduler_tick.npk) to the local timer. A worker with time left keeps its deadline. A worker that already owes a turn switches when it releases its last pin. Normal boot still stops before starting workers.

The [timer test](tests/kernel/ticks.npk) enables the first hardware interrupt. It counts 4,000 ticks while checking a running sum and the source lines of errors raised in the interrupted code. A separate count checks the interrupt controller on every tick.

In the [lock test](src/nucleus/lock_probe.npk), the main loop and timer handler share a counter. The loop waits until the interrupt controller has a request pending, releases one guard and checks that the request still has to wait. The handler takes the counter lock after the last guard ends. A [separate KVM measurement](research/2026-12-31-spin-guards.md) covers both kinds of uncontended spin guard.

The [kernel log](src/kernel/log.npk) holds the last 1,024 messages. A [test](tests/kernel/log_test.npk) checks every byte of 20,000 messages from the main loop and the timer interrupt handler. Each message keeps its time of publication. Before the clock is ready, the log counts delivered timer interrupts. If calibration fails, the kernel reports why and keeps the early log.

The serial driver uses a [range of eight ports](src/nucleus/ports.npk) granted once by the kernel. The panic handler can take over the console even if the driver failed during setup.

The first [Linux ABI definitions](src/linux/abi) cover `stat`, `sigaction`, `termios2` and `clone_args` on x86-64. [Host tests](tests/host/abi_test.npk) check the fields and bytes in both directions. A [test kernel](tests/kernel/errno_test.npk) checks the translation of 136 Linux error names to 131 numbers.

A [copy test](tests/kernel/copy_test.npk) maps program pages and transfers bytes across page boundaries. If an access fails, the kernel reports how many bytes remain. On processors with Supervisor Mode Access Prevention (SMAP), direct kernel reads and writes to those pages fault. The [copy instructions](src/floor/x86_64/copy.asm) allow access just for the transfer. Only this test creates a program address space.

[Typed copies](src/linux/records.npk) reject an incomplete structure with `EFAULT`. The test checks every possible cut in all four records. A [bounded name](src/nucleus/program_memory.npk) can end on the last byte of a page, even if the next page is missing.

While holding a spin lock the kernel can read an aligned 32-bit word in program memory or replace it if it matches an expected value. The [test](src/nucleus/copy_probe.npk) checks that a match on a read-only page reports a fault. Futex system calls and running Linux programs are still ahead.

The [ELF reader](src/formats/elf.npk) decodes x86-64 program headers and distinguishes an invalid executable from a segment that would fail during mapping. The [script reader](src/formats/script.npk) keeps the interpreter name and one optional argument from the first line. [Host tests](research/2027-01-01-interpreters.md) supply the named files and check which errors the caller gets. The kernel does not load these files yet.

## Try it

You need Linux on x86-64 with git, curl, Python 3.11 or newer, QEMU, NASM, and LLVM **20.1.8** in `/usr/lib/llvm-20/bin`. Set `LLVM_BIN` if yours is in another directory.

```sh
git clone https://github.com/shaglama/npkos.git
cd npkos
scripts/run.sh hello
```

The first run builds the Nitpick compiler, the assembler and the linker in `.tools/`, which takes a few minutes. The rate and times vary. On the [Q35 test machine](research/2027-01-01-monotonic.md) the first three lines were

```text
[    0.000000] TSC 8254 190458125840368/59659 Hz sampled batches 1 KVM absent or masked
[    0.003516] npkos: Nitpick on the bare machine
[    0.003868] command line: "hello"
```

The physical map follows, with a start and a length in hexadecimal for each range. The final line accounts for all RAM. Try `scripts/run.sh mem=64M` to see how much falls above the address limit. Each positive `mem=` before `--` can lower that limit. The kernel stops if the image or a module would extend past it.

The [command line](src/kernel/words.npk) accepts `quiet` to hide ordinary messages and `loglevel=N` to print levels below N, from 0 for silence to 8 for all messages. The last valid console setting before `--` wins. Try `scripts/run.sh quiet loglevel=7` to see the calibration, startup messages and RAM totals without the individual ranges. A panic still prints its report.

`scripts/test.sh` runs the same checks as CI on every pull request. The [compiler tests](scripts/compile-test.py) check which uses of the [kernel guards](src/nucleus/lock.npk) compile and which must fail at a particular source line.

Each night on `main`, [a separate job](.github/workflows/nightly.yml) puts [known mistakes](tests/faults/) back into temporary copies and checks that the tests catch them. Run `scripts/plant.py lost-trail` to try one, or `scripts/plant.py` for the set.

Each kernel and host build checks the [error list in `failsafe`](roadmap/patterns.md#a-kernel-for-a-test) against the compiler's report for that program. Run `scripts/failsafe.py FILE` to refresh the list after a change.

The [stack check](scripts/stack-sizes.py) compares the ten largest compiled frames at each optimization level with `main`. A frame over 1 KiB at `-O2` or 3 KiB at `-O0` needs a [documented limit](tests/stack-sizes.toml). For a local run, fetch `origin/main` or keep a local `main` branch. Set `NPKOS_STACK_BASE` to compare with a specific commit instead.

The [ABI check](scripts/abi.py) needs a C compiler (`cc` or set `CC`) and Linux userspace headers. On Ubuntu the packages are `gcc` and `linux-libc-dev`.

The ELF test needs GNU `readelf` from `binutils`. After `scripts/host-test.sh`, run these commands in Bash to check the programs and scripts in `/usr/bin` on an x86-64 host. Both tests read the files without executing them.

```sh
scripts/make-elf.py --system build/host/elf_test.O{0,2}
scripts/make-scripts.py --system build/host/script_test.O{0,2}
```

The [ACPI-off test](research/2027-01-01-acpi.md) and [real-mode boots](research/2027-01-02-setup.md#real-mode-under-seabios) need SeaBIOS 1.17.0. Its [setup script](scripts/acpi-bios.sh) copies a matching system ROM or uses curl, `dpkg-deb` and tar to extract it from a verified Ubuntu package. It caches the ROM in `.tools/bin/`.

The [EFI tests](scripts/efi.py) in the full suite need LLVM's `lld-link`, mtools and OVMF. On Ubuntu install `mtools` and `ovmf` alongside LLVM. Set `OVMF` to the directory containing `OVMF_CODE_4M.fd` and `OVMF_VARS_4M.fd` if it differs from `/usr/share/OVMF`. To build the unsigned `build/O2/BOOTX64.EFI` and try it on a temporary FAT volume, run

```sh
scripts/build.sh --efi -O2 src/npkos.npk
scripts/make-image.py -O2 --boot
```

The [boot manager tests](scripts/efi_managers.py) need the GRUB image builder's libraries. On Ubuntu 24.04 install `libdevmapper1.02.1 libefiboot1t64 libefivar1t64 liblzma5`. The [GRUB BIOS tests](scripts/setup_grub.py) also need `genisoimage`. The [setup script](scripts/loader-tools.sh) verifies the packages in `.tools/debs/` and unpacks them into a temporary directory. It leaves the host boot loader alone.

Run `scripts/make-image.py -O2 --boot-compare` for just the thirteen comparison boots. Add `--kvm` for the host CPU. The comparison includes BIOS GRUB, so it needs `genisoimage`. Use `--boot-managers` for the six GRUB EFI and systemd-boot cases alone. All these cases run under `--boot`. The comparison uses pinned SeaBIOS and OVMF builds. The other EFI cases use the `OVMF` directory above.

To build `build/O2/bzImage` and try [all three entries](research/2027-01-02-setup.md) and both GRUB command pairs in QEMU, run

```sh
scripts/build.sh --setup -O2 src/npkos.npk
scripts/make-image.py -O2 --setup --boot
```

To see the serial report through SeaBIOS, start the same image with QEMU's own loader. The debug exit device gives QEMU status 1 on a normal kernel stop.

```sh
qemu-system-x86_64 -nodefaults -display none -serial stdio -no-reboot \
    -machine q35 -m 128M -cpu max -accel tcg -bios "$(scripts/acpi-bios.sh)" \
    -device isa-debug-exit,iobase=0x501,iosize=4 -kernel build/O2/bzImage -append hello
```

[Repository checks](scripts/sharing.py) cover rules for sharing an object across threads. They follow a shared trait to the types that implement it and check how each one protects its fields. A [test kernel](tests/kernel/ref_test.npk) uses [counted owners](src/nucleus/ref.npk) for 3,000 lookups across two locks. It also releases a chain of 100,000 objects without growing the stack. Cleanup waits for the last spin guard and the outermost interrupt to finish.

## How it is made

| | |
| :--- | :--- |
| [src/floor/](src/floor/x86_64) | What Nitpick cannot say: the first instructions after the boot loader, and the few functions that the compiler expects under every program, in assembly and LLVM IR |
| [src/nucleus/](src/nucleus) | The only Nitpick code that may use raw pointers and the machine's instructions. It gives the rest of the kernel a safe way to use them |
| [src/kernel/](src/kernel), [src/drivers/](src/drivers) | Kernel services and device drivers. [A check](scripts/check-repo.py) refuses raw pointers here |
| [abi/](abi), [src/linux/](src/linux) | Linux interface descriptions and their Nitpick definitions |
| [tests/](tests) | Small kernels, the output expected from each boot, and tests that run on Linux |
| [roadmap/](roadmap/README.md) | The plan: architecture, decisions, code patterns, and what to do next |
| [research/](research) | Measurements and experiments, and [what npkos found out about Nitpick](research/findings.md) |

The [build](scripts/build.sh) links each image twice. The first link gives the addresses for the [compressed name table](scripts/symbols.py). The second adds the table after the read-only constants and checks that every code address stayed put.

The assembly is NASM's language, so NASM and LLD can build the same kernel. CI does that, too, and compares every byte that the boot loader puts into memory.

## What comes next

[The plan](roadmap/README.md) goes from here to a system that runs Debian, a desktop, and Linux's own drivers for hardware that has no driver in Nitpick yet. It has 20 milestones with more than 300 cards. Each card is one piece of work that a person or an agent can finish and test. [STATUS.md](roadmap/STATUS.md) says where to start.

[The versions on the way](roadmap/README.md#versions) each show something new: a shell in QEMU, a network, real computers that start from a USB stick, disks and the first windows, containers, Wi-Fi, a whole desktop.

If you want to work on npkos, read [AGENTS.md](AGENTS.md) first. It has the rules and the pitfalls, for people as well as for agents. Then `scripts/roadmap.py next` lists the cards that can be started.

## License

[Apache License 2.0](LICENSE)
