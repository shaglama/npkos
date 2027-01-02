# M1: The machine under control

Today npkos boots, logs its startup and command line, and stops. An unhandled processor exception produces a register dump and reaches the panic handler as `MachineFault`. After this milestone every interrupt and exception reaches Nitpick code, a fault in the kernel ends in a readable report, and there are tools to test parts of the kernel from the inside.

**Ends with**: a kernel that is interrupted 4,000 times while it computes, and a list of faults, from an address that isn't mapped to a broken stack, each with its report.

**Read first**: [architecture.md](../architecture.md), the [prototype's note](../../research/2026-12-31-a-kernel-in-nitpick.md#interrupts-and-errors), and in Intel's *Software Developer's Manual*, volume 3A, the chapters "Interrupt and Exception Handling" and "Task Management". The prototype did most of this: `git show prototype-2:src/floor/x86_64/boot.asm`.

### M1.1 One description of what the floor shares

**After** nothing

**Files** `src/floor/x86_64/{boot,entry}.asm`, `src/floor/x86_64/layout.toml`, `scripts/{layout.py,build.sh,test.sh}`

**Do** Split the assembly: `boot.asm` keeps the way from the loader to `floor_start`, a new `entry.asm` gets everything that runs later. `build.sh` and the reference build in `test.sh` take every `.asm` file in the folder, in the order of their names.

Assembly and LLVM IR use offsets written by hand. Nitpick will need them too. Describe them once, in `layout.toml`: the size of each structure, and its fields with offset, width, number of elements and purpose. Gaps are fields, too. `scripts/layout.py` writes

- `layout.inc` with `equ` lines, for `%include`,
- `layout.ll` with one small `alwaysinline` function for each field of the per-processor block that IR code uses, returning its address in address space 256. It is linked in before LLVM optimizes, so an access is one instruction with `%gs:`,
- `src/nucleus/layout.npk` with the `struct`, and with `fixed` offsets for fields that Nitpick reaches through the door.

Commit what it writes. `scripts/layout.py --check` belongs to stage 1 of `test.sh` and fails if a file is out of date. Start with the block at `%gs`: panic flag at `0x40`, 4 bytes; error trail with its count at `0x44` and eight entries of 4 bytes from `0x48`; stack limit at `0x70`, 8 bytes. LLVM fixes that last one, so the script refuses to move it.

A test kernel may need its own assembly, here for offsets and in [M1.4](#m14-all-256-vectors) for registers. Both builds add `tests/kernel/NAME.asm` when it exists. Reserve door operations from 1000 up for the test’s `test_sys6`. A normal kernel must still refuse unknown operations.

**Done when** all boots of today pass, NASM and LLD still build the same image, and no number of an offset is left in `floor.ll` or in the assembly. A test kernel compares where Nitpick finds each field with where assembly finds it.

**Must catch** a field moved by hand in `layout.inc`: `--check` complains.

**State** done (#12)

**As built** [layout.toml](../../src/floor/x86_64/layout.toml) describes the entire processor page, including space for [M1.6](#m16-the-processors-own-block-and-the-stack-for-interrupts). Run `scripts/layout.py` after a change and update the matching field tests in `tests/kernel/layout_test.{npk,asm}`. Both builds assemble a test kernel's own file last. Operation 1000 calls its optional `test_sys6` or returns `-38` if absent ([N13](../../research/findings.md#n13-the-linkers-place-an-orphan-global-offset-table-differently)).

### M1.2 Selectors, task state and stacks for the worst faults

**After** M1.1

**Files** `src/floor/x86_64/{boot,entry}.asm`

**Read** `git show prototype-2:src/floor/x86_64/boot.asm`, from `gdt:` to `lidt`

**Do** Build the descriptor table with Linux's selectors, because programs can see some of them:

| Selector | | Value |
| :--- | :--- | :--- |
| `0x08` | kernel, 32-bit code, only for booting | `0x00cf9b000000ffff` |
| `0x10` | kernel code | `0x00af9b000000ffff` |
| `0x18` | kernel data | `0x00cf93000000ffff` |
| `0x20` | user, 32-bit code; as a selector `0x23` | `0x00cf7b000000ffff`: not present |
| `0x28` | user data; `0x2b` | `0x00cff3000000ffff` |
| `0x30` | user code; `0x33` | `0x00affb000000ffff` |
| `0x40` | the task state, 16 bytes | made at boot |

The code segment for 32 bits stays "not present" until [M15.20](15-screen-and-sound.md), which needs it for Wine. A program that could jump there would have ways into the kernel that nobody has written yet: on AMD's processors `syscall` in 32-bit code goes to an entry of its own.

The task state has 104 bytes: the stack for traps from user mode at +4, four interrupt stacks at `+0x24`, `+0x2c`, `+0x34` and `+0x3c` for NMI, double fault, machine check and debug exception, and 104 at `+0x66`, which means "no I/O bitmap". Each of the four has 16 KiB, like the stack for a panic: 8 KiB above its limit word, and below that the reserve for code without a stack check. The address in the task state is 16 bytes below the top; what lies above it belongs to the entry code ([M5.4](05-first-programs.md)).

Set the control registers in one place, each bit with its name: `CR0` PE, MP, ET, NE, WP, AM and PG, without EM and TS (AM lets a program ask for alignment checks); `CR4` PAE, PGE, OSFXSR and OSXMMEXCPT; `EFER` SCE, LME and NXE. Check for optional bits before setting them. In particular, a machine without NX must reach the diagnostic of [M1.13](#m113-what-the-processor-can-do) without a fault at `wrmsr`.

**Done when** all boots pass at both levels with `-cpu max` and with `-cpu qemu64`, and a kernel prints the selectors it runs with: `cs 0x10, ss 0x18, tr 0x40`.

**Must catch** the busy type `0x8b` instead of `0x89` in the task state's descriptor: `ltr` faults and the machine resets.

**State** done (#14)

**As built** [boot.asm](../../src/floor/x86_64/boot.asm) already puts the task state and the writable descriptor table in the processor page at the places planned in [M1.6](#m16-the-processors-own-block-and-the-stack-for-interrupts). RSP0 starts on the boot stack. Each of the four interrupt stacks has the processor address and the limit word in the last 16 bytes. [selectors.asm](../../tests/kernel/selectors.asm) checks the live tables and registers. CI boots every case on `max` and `qemu64`, plus this test without NX. [M1.13](#m113-what-the-processor-can-do) gives the missing feature its diagnostic.

### M1.3 The door, second edition

**After** M1.1

**Files** `src/nucleus/{door,ports}.npk`, `src/floor/x86_64/floor.ll`, `src/drivers/uart.npk`, `scripts/check-repo.py`

**Read** [the pattern](../patterns.md#an-operation-of-the-machine), findings [N06](../../research/findings.md#n06-a-read-from-a-device-can-disappear) and [N11](../../research/findings.md#n11-a-machine-operation-cannot-return-a-number-below-zero)

**Do** Add the operations that the next cards need: ports with 16 and 32 bits; `read_msr`, `write_msr`; `cpuid(leaf, subleaf)` into four words; reading `cr2`, `cr3` and `cr4`; `interrupts_save`, which turns interrupts off and says whether they were on, and `interrupts_restore`; `wait_for_interrupt` (`sti; hlt` in one operation, so that no interrupt slips in between); `relax` (`pause`); `cycles` (`rdtsc`); loads and stores of registers with 8, 16, 32 and 64 bits, `volatile` in the IR; `address_of`; `state_address`; `stop`.

A port or an MSR can break memory: some devices copy data where they are told. So the door is for the nucleus only: elsewhere `check-repo.py` refuses every import from `door.npk` but the error `DoorMismatch`. `ports.npk` gives safe code a value instead: `ports_claim(first, count)` returns `Ports { sealed first; sealed count }` or fails, and `read8(@p, offset)` checks the offset. The nucleus keeps what is dangerous to itself: `0x00`–`0x0f`, `0x20`, `0x21`, `0x80`–`0x8f`, `0xa0`, `0xa1`, `0xc0`–`0xdf` and `0xcf8`–`0xcff`. A range can be claimed once.

Only hand out ports known to be safe for the device. A list of forbidden numbers alone would miss devices that can do DMA at an address assigned by the firmware. Check the whole width of each access. Keep a way for `panic` to write to COM1 after the first claim, since it opens the console again today.

**Done when** `uart.npk` works with `Ports` and has no import from `door.npk`; a kernel claims a range twice, and one of the forbidden ranges, and is refused both times; at `-O2` two reads of a register whose values nobody uses are still two instructions (look for them with `llvm-objdump` in the test).

**Must catch** a load of a register without `volatile`: the instruction disappears.

**State** done (#15)

**As built** [ports.npk](../../src/nucleus/ports.npk) hands out only COM1, all eight ports together, with byte access. The first word of the kernel state holds its atomic claim. M1.7 adds two words for the timer. Only a processor already in `floor_panic` can take the console over. [machine.npk](../../tests/kernel/machine.npk) exercises the checks, and [check-registers.py](../../scripts/check-registers.py) counts two loads of each width after optimization. The processor test checks that interrupts are off on entry.

### M1.4 All 256 vectors

**After** M1.2, M1.3

**Files** `src/floor/x86_64/{entry.asm,floor.ll,layout.toml}`, `src/nucleus/trap.npk`

**Read** `git show prototype-2:src/floor/x86_64/boot.asm`, from `trap_entry`; [interrupts and errors](../../research/2026-12-31-a-kernel-in-nitpick.md#interrupts-and-errors)

**Do** One stub for each vector, made with `%rep`, 16 bytes apart. Each pushes the vector's number, and a zero before it if the processor doesn't push an error code. It does so for 8, 10 to 14, 17, 21, 29 and 30. All stubs go to `trap_entry`, which

- builds the frame in the order of Linux's `user_regs_struct`: r15, r14, r13, r12, rbp, rbx, r11, r10, r9, r8, rax, rcx, rdx, rsi, rdi, one word, rip, cs, flags, rsp, ss,
- clears the direction flag, aligns the stack to 16 bytes, and sets rbp to zero,
- calls `floor_trap`, which saves the compiler's error trail (36 bytes from `0x44` of the block), calls `trap_handle(frame, vector)` in Nitpick, and puts the trail back,
- restores everything and returns with `iretq`.

These 21 words are the first 168 bytes of `user_regs_struct`; the rest, the segment registers and their bases, belongs to the thread. The one word between `rdi` and `rip` is the error code, or 0. For a system call it is the call's number, `orig_rax`. The stub has pushed two words, so `trap_entry` exchanges the vector with `rdi`: `xchg rdi, [rsp]`. From then on the vector is in the register, and `rdi` in its place.

All gates are interrupt gates (`0x8e`). Vectors 2, 8, 18 and 1 (NMI, double fault, machine check, debug exception) use their own stacks, and the limit word changes with the stack. `swapgs` when the interrupted code was a program: write it now, test it in [M5.4](05-first-programs.md).

**Done when** `int3` in the middle of a computation returns to it with all registers as before. The test kernel puts a known number into each register, and compares after the interrupt; this part is assembly in `tests/kernel/`.

**Must catch** two registers swapped in the restore; the error trail not saved: a test raises an error, is interrupted by a handler that also raises one, and then checks the lines of its own.

**State** done (#16)

**As built** [boot.asm](../../src/floor/x86_64/boot.asm) installs the gates after loading the task state. [entry.asm](../../src/floor/x86_64/entry.asm) builds the generated `Frame`. A kernel entry on a dedicated stack checks the GS base against its stack header and restores the original base and limit. [interrupts.asm](../../tests/kernel/interrupts.asm) checks every gate and stub, then tests register and error-trail restoration, including an entry with a temporary zero GS base. Only the test image supplies `test_trap` (operation 1001). An unhandled invalid instruction and a double fault on a broken stack already reach `MachineFault`. Extend those tests with the reports in M1.5. Actual user entry waits for M5.4.

### M1.5 A report for every exception

**After** M1.4

**Files** `src/kernel/exceptions.npk`, `src/kernel/panic.npk`, `tests/kernel/faults.{npk,asm}`, `tests/boot/cases.toml`

**Do** An exception in the kernel is a mistake, so it ends in a panic with everything that helps to find it: the exception's name and number, the error code in words (for a page fault: read or write, present or not, by a program or the kernel, a reserved bit, an instruction fetch), `cr2`, `rip`, the flags, all registers in hexadecimal, and the lines of the error trail if there are any. Then `failsafe` gets `MachineFault`. (Once there are programs, a debug exception in the kernel can be their doing: [M5.4](05-first-programs.md).)

`faults.npk` makes the fault that the command line names: `read-nothing` and `write-nothing` (an address above the first GiB), `non-canonical` (a general protection fault), `undefined` (`ud2`), `breakpoint`, `bad-stack` (rsp points to nothing, then a push: a double fault). Reading address 0 or writing to code is no fault yet, because the start maps the first GiB for everything. Those two come with [M2.3](02-memory.md).

**Done when** there is a case for each, and it compares the whole report except for the registers that differ between `-O0` and `-O2`. `cases.toml` needs a way to say "some number here". A fault in the middle of the report ends with status 70, so the flag for that is set before the first line is written.

**Must catch** the double fault's gate without its own stack: the machine resets itself, and `boot-test.py` says so.

**State** done (#17)

**As built** The floor captures CR2 at entry and restores the interrupted error trail before switching to the panic stack. [exceptions.npk](../../src/kernel/exceptions.npk) prints the report before `failsafe` gets `MachineFault`. The processor's panic flag is 1 during the report and 2 after it. A second fault stops with status 70 in either case. [faults.asm](../../tests/kernel/faults.asm) supplies the fault sites, including the two tests from M1.4. A hardware breakpoint in the register dump tests the second fault. The harness resolves the expected RIP from the image's symbols. QEMU 8.2.2 and 10.2.1 differ on the saved resume flag and CR2 after a non-canonical access. The test samples RSP before the fault, then the saved flags and CR2 through a separate debug port, so the harness can compare the entire report byte for byte.

### M1.6 The processor's own block and the stack for interrupts

**After** M1.4

**Files** `src/floor/x86_64/{entry.asm,layout.toml}`, `src/nucleus/percpu.npk`

**Do** Each processor has a block of 4 KiB at `%gs:0`. Its first fields, 8 bytes each unless noted: its own address `0x00`, top of the running thread's kernel stack `0x08`, a program's stack pointer during `syscall` `0x10`, depth of interrupts `0x18`, reasons not to switch threads `0x20`, "a switch is due" `0x28`, the running thread `0x30`, the list of held locks `0x38`, panic flag `0x40`, error trail `0x44` to `0x67`, the processor's number `0x68`, stack limit `0x70`. Keep the task state at `0x400` and the table of descriptors at `0x480`, in place since [M1.2](#m12-selectors-task-state-and-stacks-for-the-worst-faults). Each processor needs its own copy because the descriptor names that processor's task state.

An interrupt from a device (vector 32 and up) that hits the kernel moves to the interrupt stack of 32 KiB, if it isn't there yet, and changes the limit word with it. An exception stays on the stack it hit. `percpu.npk` has the functions `cpu_number`, `in_interrupt` and `thread_here`.

**Done when** a kernel calls a function that uses 20 KiB of stack in an interrupt handler while the interrupted code has less than that left, and both go on correctly; a second one uses 40 KiB in the handler and ends in `StackExhausted`.

**Must catch** the limit word not put back after an interrupt.

**State** done (#18)

**As built** The boot processor's block holds the top of its device interrupt stack at `%gs:0x78`. The 32 KiB includes the 8 KiB reserve. [entry.asm](../../src/floor/x86_64/entry.asm) leaves the saved frame on the interrupted stack. Only the outermost device handler switches stacks. Ordinary exceptions keep the active stack and the four dedicated fault stacks still work as before. [percpu.npk](../../src/nucleus/percpu.npk) reads the processor number, interrupt state and thread identity through the door. The identity is zero until there are threads.

[The test](../../tests/kernel/interrupt_stack.npk) uses software interrupts with only 16 KiB above the boot stack limit. It checks a nested device vector and a breakpoint, uses a 20 KiB array, and checks the restored pointers and depth. A second boot asks for 40 KiB and reaches `StackExhausted`. The test build keeps the two calls separate at `-O2` ([N15](../../research/findings.md#n15-noinline-is-missing-from-the-llvm-output)).

### M1.7 The first interrupts from a device

**After** M1.6

**Files** `src/nucleus/pic.npk`, `src/kernel/pit.npk`, `tests/kernel/ticks.npk`

**Read** Intel’s [8259A](https://www.scs.stanford.edu/23wi-cs212/pintos/specs/8259A.pdf) and [8254](https://www.scs.stanford.edu/23wi-cs212/pintos/specs/8254.pdf) data sheets and `git show prototype-2:tests/kernel/ticks.npk`

**Do** The old interrupt controller starts with vectors that belong to exceptions, and the firmware leaves its timer running. So a double fault may be a tick of the clock. Move it first: commands `0x11` to ports `0x20` and `0xa0`, then `0x20` and `0x28` (the first vectors), 4 and 2 (how the two are connected), 1 and 1 to ports `0x21` and `0xa1`. Mask all lines with `0xff`. Do this before the first `sti` of every kernel, also when the newer controllers take over later.

For the test, use timer 0: command `0x34` to port `0x43`, then the divisor of 1,193,182 Hz, low byte first, to port `0x40`. Line 7 and line 15 can fire without a cause: read the in-service register (command `0x0b`) and ignore them, but tell the first controller about line 15.

**Done when** `ticks` counts 4,000 interrupts while the main code computes a sum that depends on every step and raises and handles errors all the time, and both come out right, at both levels.

**Must catch** no "end of interrupt": the test stops after one tick and runs into the time limit.

**State** done (#19)

**As built** Every kernel passes through [initialize](../../src/nucleus/pic.npk) before `main`, with interrupts disabled. It moves the controllers to vectors 32 through 47 and masks every input. The nucleus owns their ports and the shared timer control port. [pit.npk](../../src/kernel/pit.npk) requests one run at about 4 kHz on the boot processor. The handler masks line 0 before acknowledging the last request, so even a late reader sees the exact count. Finishing the run disables interrupts again. Spurious line 15 gets a specific acknowledgement for cascade line 2 on the primary. Other unclaimed hardware requests still reach the exception report.

[The test](../../tests/kernel/ticks.npk) runs for one tick or 4,000. Its [assembly](../../tests/kernel/ticks.asm) counts requests independently in the in-service register and enters both spurious vectors during the first tick. The main loop checks a rotating sum and a two-site error trail while the handler raises and handles another error. The boot processor is still the only one running. The clock for general use comes in [M3.39](03-threads-and-time.md#m339-monotonic-time-on-the-boot-processor).

### M1.8 Tests from the inside, and on the host

**After** nothing

**Files** `tests/kernel/check.npk`, `scripts/{boot-test.py,host-test.sh,test.sh}`, `tests/boot/cases.toml`, `tests/host/`, `AGENTS.md`

**Do** Today a case compares everything that a kernel prints. For tests from the inside, add a second form of case: `checks = ["names", …]`. The kernel prints `ok NAME` for each check and `fine` at the end, and the script compares the list. `check.npk` has `check(@t, "name", condition)` and `check_equal` for numbers and strings, which prints both values if they differ, goes on, and makes the kernel leave with status 2 at the end.

More for the script: `cpus`, `memory`, `machine` and `options` in a case; `--kvm`; `--repeat N` for tests that depend on time; as many boots at once as the host has processors, but not more than 8; the time each took, if it was more than 5 seconds. A kernel that prints nothing for the time limit is reported with its last line.

Keep helper modules such as `check.npk` out of the list of roots that `test.sh` builds. Each part of the kernel gets a small kernel for its tests, so that a change builds only a few of them. Compiling grows faster than the source: 2,000 lines take 1 second, 34,000 lines 44 seconds, and LLVM another 34.

Host tests are programs in `tests/host/`. `host-test.sh` compiles each with `npkc`, links it with the compiler's own runtime, `.tools/npk/npkrt.o`, and runs it on the developer's Linux, at `-O0` and `-O2`. Status 0 is good. They are for code that doesn't need a kernel: `src/formats/` and `src/structures/`, which import nothing from the nucleus. `check-repo.py` makes sure of that.

**Done when** the cases of today still pass; a test kernel with three checks, one of them wrong, is reported with the name and both values; and a host test runs as part of `test.sh`.

**Must catch** a kernel that stops after the second of three checks without saying so.

**State** done (#13)

**As built** [check_test.npk](../../tests/kernel/check_test.npk) shows the three checks. The compiler refuses two functions with the same name, so `check_equal` compares signed numbers and `check_equal_text` compares strings. [cases.toml](../../tests/boot/cases.toml) gives the optional QEMU settings. A boot has 30 seconds and a timeout reports the last line. [decimal_test.npk](../../tests/host/decimal_test.npk) runs the console's signed number conversion on Linux. The build merges repeated constants before linking ([N14](../../research/findings.md#n14-duplicate-constants-at--o0)).

### M1.9 The list of errors in `failsafe` writes itself

**After** nothing

**Files** `scripts/failsafe.py`, `src/npkos.npk`, `tests/kernel/{errno_test,faults,interrupt_stack}.npk`, `scripts/test.sh`

**Do** Generate the error arm of `failsafe` from `npkc ROOT --reach OUT`. Use the module's name for identities outside the prelude. The pinned compiler permits this even for indirectly imported modules. Write only between two marks. Preserve the exit status and any special handling for individual errors.

Check the generated arms with `scripts/failsafe.py --check ROOT…` after verifying the pinned compiler. Start with the kernel and the three tests above. [M1.16](#m116-the-remaining-error-lists) covers the other roots and sharing the compiler run with the build.

Keep manually acknowledged errors from dynamic raises outside the generated region while [N35](../../research/findings.md#n35-raising-an-error-through-a-parameter) is open. Exclude those identities from generation to avoid duplicate arms. The [errno test](../../tests/kernel/errno_test.npk) needs `Restart` and `FrameBadGive` even when `--reach` omits them.

**Done when** removing a name, adding one that isn't needed, and a new error in a module are all repaired by the script; and the script is idempotent.

**Must catch** two errors with the same name in two modules: the script has to use the module's name, or stop with a clear message.

**State** done (#96)

**As built** The [generator](../../scripts/failsafe.py) asks the pinned compiler about a temporary copy with the generated arm removed. It sorts the identities and subtracts the explicit arms. It checks a changed result with the compiler before writing any root. Keep the runtime import for the allocator even when the error appears under `frame_errors`.

Stage 3 runs the [generator test](../../scripts/test-failsafe.py), which introduces two errors called `Bad` through indirect imports. A version that dropped module names failed with `NITPICK-RESOLVE-002`. The [errno boots](../../tests/kernel/errno_test.npk) still check both dynamic raises through a distinct wildcard exit. See [the pattern](../patterns.md#a-kernel-for-a-test) for the marks and manual arms.

### M1.10 Planted faults

**After** M1.5, M1.7, M1.8, M1.9, M1.16

**Files** `scripts/plant.py`, `tests/faults/*.toml`, `.github/workflows/nightly.yml`

**Do** Keep the faults that the cards name. A file has the fault's name, the source file, the text to replace, the new text, and the test that has to fail. `scripts/plant.py [NAME]` copies the tree to a temporary folder, plants one fault at a time, builds only the kernels that the test needs, and expects the failure. The text to replace must occur exactly once, so a fault that no longer fits is reported, too.

A new workflow runs all of them each night, with a time limit, on `main` only. It opens no issues by itself; a red run is enough.

**Done when** the faults of M1.1 to M1.9 are there and each is caught.

**Must catch** a planted fault that changes nothing, such as a changed comment: the script reports that the test passed.

**State** done (#100)

**As built** The [runner](../../scripts/plant.py) checks the unchanged copy before each of the [ten faults](../../tests/faults/). M1.4 has two, one for registers and one for the interrupted error trail. The seven boot faults use the ordinary serial and exit checks at both levels. The other three check the generated layout, the optimized register loads and the compiler's diagnosis of ambiguous error names.

The [nightly job](../../.github/workflows/nightly.yml) runs on `main` at 04:17 UTC with a 30 minute limit. Pull requests run the [runner tests](../../scripts/test-plant.py) and check that each edit still fits exactly once. Changing only a comment in `layout.toml` produced `test passed with the fault in place` and a failing exit. See [how to add a fault](../verification.md#the-rule-of-the-planted-fault).

### M1.11 The kernel's log

**After** M1.7, M1.8

**Files** `src/kernel/log.npk`, `src/kernel/write.npk`, `src/drivers/uart.npk`

**Do** All messages go into a ring of 256 KiB, each with a number that never repeats, the time, one of Linux's eight levels, and its text. Printing to consoles is a second step, so that a slow serial port never holds up the code that logs, except after a panic.

`write.npk` puts numbers and text into a fixed buffer without a heap: decimal with sign, hexadecimal with a width, sizes ("256 MiB"), a string, one byte at a time. Text that doesn't fit is cut, with a mark. The console shows `[    1.234567] text`.

It must work in an interrupt handler, before memory management exists, and in a panic that happened while the log's lock was taken. So the panic path doesn't wait for the lock.

**Done when** checks cover: numbers at the edges (the smallest `int64`), a message longer than the buffer, the ring overwritten twice, a panic inside a log call, and 10,000 messages from an interrupt handler and the main code at once, all whole.

**Must catch** a reader that doesn't look at the message's number again after copying: a message that is overwritten in the meantime comes out half old, half new.

**State** done (#20)

**As built** The [ring](../../src/nucleus/journal.npk) has 1,024 slots of 256 bytes. Each holds four words and up to 224 bytes of text. The writer on the boot processor masks interrupts while it publishes a record. A busy writer or an exhausted sequence returns zero. Readers check the number on both sides of an atomic copy and leave the previous message intact on failure.

The [console](../../src/kernel/log.npk) drains a snapshot up to a fixed number. Times count delivered PIT ticks and stay zero before the first tick, pending M3.39. A panic prints up to eight recent messages, then tries to record each diagnostic line and sends it straight to the UART even when the writer is busy. A door mismatch bypasses the log entirely.

[The test](../../tests/kernel/log_test.npk) uses a hardware watchpoint to replace a record during a read and to panic during a write. It also checks 10,000 messages each from main and the timer handler. The test pauses IRQ0 every 512 ticks until both streams have been verified through that batch. This keeps a burst of interrupts from overwriting unchecked messages when a virtual CPU falls behind. [Host tests](../../tests/host/write_test.npk) cover formatting and truncation.

### M1.12 The command line

**After** M1.8

**Files** `src/kernel/words.npk`, `src/formats/words.npk`

**Do** Linux's rules, since boot loaders and people know them: words divided by blanks, double quotes around blanks, `name=value`, `-` and `_` in names are the same, and everything after `--` is for the first program. Functions: `word_is(name)`, `word_value(name)`, `word_number(name)` with `K`, `M` and `G`, `words_for_init()`. Splitting is a parser in `src/formats/`, with host tests.

One table lists every word that npkos knows, with its meaning, or with the reason why it is ignored, such as `splash`. The first ones: `console=`, `quiet`, `loglevel=`, `panic=` (seconds until a restart, with -1 for at once), `init=`, `rdinit=`, `mem=`, `maxcpus=`, `clearcpuid=`, `trace`. Those for the root follow in [M10.4](10-storage.md).

Any other word goes to the first program as an argument, or as part of its environment if it has a `=`. But a name with a dot goes nowhere, because on Linux that is an option of a module (`usbcore.autosuspend=-1`). The [description of the command line](https://docs.kernel.org/admin-guide/kernel-parameters.html) says so.

**Done when** host tests cover quotes that don't end, 2,048 bytes without a blank, the same name twice (the last one counts), an empty value, and the command lines of the installers of Debian, Fedora and Arch.

**Must catch** a value read past the end of the line.

**State** done (#21)

**As built** [The parser](../../src/formats/words.npk) borrows two read-only slices for each word. The name and value stay separate so an assignment with a quoted value needs no copy. An unmatched quote takes the rest of the line. The [boot reader](../../src/formats/pvh.npk) stops at the first zero, 2,048 bytes or the end of the boot mapping, whichever comes first.

[The kernel](../../src/kernel/words.npk) looks up the last occurrence before `--`. A missing word, a bare flag and an empty value are distinct. Signed decimal numbers accept binary K, M and G suffixes in either case. Invalid or overflowing numbers give `NIL`. The serial console applies `quiet` and `loglevel=` in order. The option table reserves the other names for their subsystems. `words_for_init()` and `next_init` give arguments and environment entries in order, keeping only the last assignment to each environment name. Everything after `--` is an argument.

[Host tests](../../tests/host/words_test.npk) include examples adapted from [Debian preseeding](https://www.debian.org/releases/stable/amd64/apbs02), [Fedora installation media](https://discussion.fedoraproject.org/t/modifying-grub-menu-in-everything-netinst-iso/172418) and [Arch installation media](https://bbs.archlinux.org/viewtopic.php?id=275652). The [boot test](../../tests/kernel/words_test.npk) reads options from the actual PVH command line.

### M1.13 What the processor can do

**After** M1.3, M1.8, M1.11, M1.12

**Files** `src/nucleus/cpu.npk`, `src/kernel/processor.npk`

**Read** Intel SDM volume 2A, `CPUID`; AMD's *Programmer's Manual* volume 3, appendix E

**Do** Read `cpuid` once at boot into a table: vendor, family, model, stepping, name, sizes of addresses, and each feature that npkos uses as a named bit. The names are those in Linux's `/proc/cpuinfo`, because that file will need them.

Necessary, or npkos stops with a sentence that says what is missing: `nx`, `syscall`, `fxsr`, `sse2`, `cx8`, `pge`. Everything else is used if it is there: `pcid`, `invpcid`, `smep`, `smap`, `umip`, `fsgsbase`, `xsave`, `xsaveopt`, `xsavec`, `erms`, `fsrm`, `pdpe1gb`, `x2apic`, `tsc_deadline_timer`, `constant_tsc`, `nonstop_tsc`, `rdrand`, `rdseed`. The word `clearcpuid=NAME` turns a feature off, for tests.

A feature bit isn't enough when a hypervisor hides something else, so code asks this table and never `cpuid` itself.

**Done when** kernels boot with `-cpu qemu64`, `-cpu max` and, with KVM, `-cpu host`, and print the same list as Linux's `/proc/cpuinfo` in the same machine, for the features named here.

**Must catch** a feature that is used although the processor lacks it: a boot with `-cpu qemu64,-nx` has to end with the sentence, not with a fault.

**State** done (#22)

**As built** [The floor](../../src/floor/x86_64/boot.asm) keeps leaves 1 and `0x80000001` from the checks before long mode. [The nucleus](../../src/nucleus/cpu.npk) reads the remaining leaves within their advertised bounds. The boot processor's table belongs to `main`. Use `has(@cpu, Feature.Smap)` and its relatives for feature decisions. A missing required feature stops the main kernel with status 2 and a serial diagnostic even under `quiet`. The last `clearcpuid=NAME` before `--` removes that feature from the table. Disabling XSAVE also disables XSAVEOPT and XSAVEC.

The [processor test](../../tests/kernel/processor_test.npk) prints the fields used for the [comparison with Linux](../../research/2026-12-31-processor.md). The boot cases exercise all six missing features. QEMU can ignore an unsupported EFER bit, so [selectors.asm](../../tests/kernel/selectors.asm) checks the request as well as the live register. Forcing the NX request fails that check. Claiming NX unconditionally in the table fails the boot that expects the diagnostic.

### M1.14 Names for addresses

**After** M1.5

**Files** `scripts/{symbols.py,build.sh}`, `src/kernel/symbols.npk`

**Do** A report with bare addresses costs its reader ten minutes each time. Link twice: after the first link, `symbols.py` reads the names of functions with `llvm-nm`, sorts them, and writes an object with a table of addresses and compressed names. The second link takes it into a section after the constants, so no function moves. Check that: the addresses of both links must be the same.

Build with `--frame-pointer=all`, so that the report can walk the frames. Each step checks that the next frame is on the same stack and higher up. The report then has lines like `heap_free+0x42`.

**Done when** the report of a fault three calls deep names all three functions, at both levels; the table costs less than 5% of the image; the reference image is still the same.

**Must catch** a frame pointer that points to itself: the walk has to end.

**State** done (#23)

**As built** [symbols.py](../../scripts/symbols.py) takes LLVM functions and assembly entry labels in the high kernel text. It stores the low 32 bits of each address and reuses the previous name's common prefix. Both links must agree on all text symbols and the end of code. The final read-only segment must contain the expected table, strictly below 5% of the first link's loaded file bytes, excluding zero-fill. NASM and LLD take the same table for the reference link.

[The unwinder](../../src/nucleus/unwind.npk) saves the instruction and at most 15 callers. It reads only aligned, non-overlapping pairs on the original kernel stack. A saved return address names the last byte of the call. [The report](../../src/kernel/symbols.npk) keeps the register dump even if no symbol matches. Inlined functions and tail calls can leave no frame. M2.7 must update the bounds when it moves the stacks.

[The fault probes](../../tests/kernel/faults.asm) exercise three Nitpick callers, a loop and a link into the interrupt stack. The boot test gets call offsets independently from disassembly. Allowing a repeated frame duplicates the first caller. Reading past the stack reveals a planted return address. Both changes fail the tests at both levels.

### M1.15 No function with a huge frame

**After** nothing

**Files** `scripts/stack-sizes.py`, `scripts/{build.sh,test.sh}`

**Do** `llc` can write the size of every frame (`--stack-size-section`, read with `llvm-readobj --stack-sizes`). The check fails if a function of `src/` needs more than 1 KiB at `-O2` or 3 KiB at `-O0`, and prints the ten largest. In the prototype the mean was 110 bytes at `-O0`; the largest frames come from structures that are built from long literals.

A function that has a good reason gets a line in `tests/stack-sizes.toml` with the reason and its limit.

**Done when** the check runs on `npkos` and all test kernels, and says how much the ten largest have grown since `main`.

**Must catch** a local array of 4 KiB.

**State** done (#99)

**As built** [The build](../../scripts/build.sh) saves each LLVM object with frame records as `NAME.stack.o` and strips the records and their relocations for linking. [The check](../../scripts/stack-sizes.py) requires coverage of all defined LLVM functions, including test harnesses. It charges inlined work to its caller. [The limits](../../tests/stack-sizes.toml) cover each name at its largest across the images, with separate names for the entry points of each test.

At each level the ten largest frames show the change in bytes against the same image on `main`. Only the images needed for comparison are rebuilt from the base, with the current tools and flags. A missing function or image reads `new`. Both [planted arrays](../../research/findings.md#a-local-array-after-inlining) failed at both levels, including the probe inlined into a test entry point.

### M1.16 The remaining error lists

**After** M1.9

**Files** `tests/{host,kernel}/*.npk`, `scripts/{build.sh,host-test.sh,test.sh,failsafe.py}`

**Do** Generate the remaining error arms. Preserve explicit handling for exceptional exits and dynamic raises. Check every root in CI, including newly added roots. Reuse the reachability reports from the ordinary builds so the check does not require a separate compilation of every program.

**Done when** the generator makes no further changes to any root, all boots and host tests pass, and an obsolete generated arm fails the normal test command even if the compiler accepts it.

**Must catch** a new test kernel with a complete hand-written list and no generator marks. Removing the marks from a host program must fail too.

**State** done (#97)

**As built** All 45 kernels and 32 host programs have [marked arms](../patterns.md#a-kernel-for-a-test). Six host programs still distinguish `OutOfBounds` with exit 91. The errno kernel keeps its two dynamic raises above the marks. Regenerating all 77 lists a second time left every file unchanged.

[Kernel](../../scripts/build.sh) and [host](../../scripts/host-test.sh) builds ask [the generator](../../scripts/failsafe.py) to compile the real root once with `--reach`. It compares the arm before publishing the IR. This covers new roots as they enter either build, including concurrent builds of the same kernel. Only regeneration needs a temporary source copy.

Removing the marks from a new test kernel with a complete list and from a host program stopped both builds. An extra `RequiresViolated` passed the compiler but failed the host build. [The generator test](../../scripts/test-failsafe.py) also checks that neither failure publishes IR or changes the source.
