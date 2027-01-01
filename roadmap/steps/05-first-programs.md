# M5: The first programs

A program that was compiled for Linux starts, computes, prints and ends. Its mistakes are its own: they end the program and never the kernel.

**Ends with**: a static "hello" in Nitpick, one in C with glibc, and busybox's `sh -c "echo …"`, each unchanged from a Linux system, with the same output as there.

**Read first**: [From a program's call to an answer](../architecture.md#from-a-programs-call-to-an-answer), [Errors and numbers](../architecture.md#errors-and-numbers), the [System V ABI for x86-64](https://gitlab.com/x86-psABIs/x86-64-ABI), and the [survey](../../research/2026-12-31-what-linux-programs-ask-for.md). The prototype ran all three programs: `git show prototype-2:src/kernel/linux.npk`.

### M5.1 Linux's structures and constants

**After** nothing

**Files** `abi/*.toml`, `scripts/abi.py`, `src/linux/abi/*.npk`, `scripts/test.sh`

**Read** decision [D16](../decisions.md#d16-the-interface-is-described-once-and-a-c-compiler-checks-it); the headers in `/usr/include/linux` and `/usr/include/asm`

**Do** One file for each area: `files.toml`, `memory.toml`, `signals.toml` and so on. A structure has its C name, the header, and its fields in order with their types. Constants have a header, a name and a value. `scripts/abi.py add linux/fcntl.h 'O_*'` asks the C compiler for the values and writes them into the file. So nobody types a number.

From that the script writes Nitpick: `pub fixed` constants, and structures whose padding has names, `gap0` and so on, and is zero unless somebody sets it. The code that copies a structure to a program accepts only types that the script has made, because only those are known to have no hidden padding.

`scripts/abi.py --check` compiles a C file with one static assertion for each size, offset and constant, against the headers of the system. It is part of stage 1. Not every constant is in every version of the headers: those that are missing are listed, not failed.

**Done when** `stat`, `sigaction`, `termios2` and `clone_args` with their constants are there and checked.

**Must catch** two fields swapped; a constant with one digit changed.

**State** done (#88)

**As built** [The generator](../../scripts/abi.py) reads [four descriptions](../../abi). It checks the size and alignment of each structure and the type, size and offset of every member against the x86-64 Linux userspace headers. The constants include open flags, file modes, signal actions, terminal settings, the four `termios2` requests and clone flags and version sizes. [N34](../../research/findings.md#n34-linux-constants-in-the-prelude) explains the `LINUX_` prefix.

[The host test](../../tests/host/abi_test.npk) checks the Nitpick sizes and the bytes emitted by each typed encoder, including dirty gaps. A [different record](../../tests/refuse/abi_impostor.npk) with the same fields fails to compile. Swapping the UID and GID, changing 64 to 65 for `O_CREAT` and changing the sign of `st_size` each failed a C assertion after regeneration. A missing macro was reported and accepted. [M5.3](#m53-copying-to-and-from-a-program) still owns the transfer to program memory.

### M5.2 Errors with their names

**After** M5.1

**Files** `src/kernel/errors.npk`, `src/linux/errno.npk`

**Do** One `error:` for each name in `errno.h`. That makes 131 numbers from 1 to 133, because 41 and 58 are not in use, and a few names that share one: `EWOULDBLOCK` is `EAGAIN`, `EDEADLOCK` is `EDEADLK`, `ENOTSUP` is `EOPNOTSUPP`. `errno_of(Error)` is one `pick`. Errors of the nucleus that a program can cause are translated there, too: `NoMemory` becomes `ENOMEM`. An error that has no number stops the kernel, because it means that a mistake of ours was about to become a wrong answer.

`Restart` is an error that never reaches a program: the call is to be made again after a signal ([M6.8](06-processes.md)).

**Done when** the numbers agree with the header for all names, and 41 and 58 have none.

**Must catch** two names with their numbers exchanged.

**State** done (#89)

**As built** [The ABI generator](../../scripts/abi.py) reads [136 names](../../abi/errnos.toml) for 131 positive numbers. The [declarations](../../src/kernel/errors.npk) keep all names distinct. In addition to the three pairs above, `EFSBADCRC` shares `EBADMSG` and `EFSCORRUPTED` shares `EUCLEAN`. Older headers can lack these spellings. The checker reports missing names, rejects an unrecorded header name and checks both gaps in the range.

[The mapper](../../src/linux/errno.npk) gives `NoMemory` the number of `ENOMEM`. Its last arm raises the original error. [The test kernel](../../tests/kernel/errno_test.npk) checks every number in order, the five alias pairs, two negative answers and the panics for `Restart` and `FrameBadGive`. Swapping `EPERM` and `ENOENT` in the description failed both C assertions. Exchanging the two generated arms failed the number test at both levels.

### M5.3 Copying to and from a program

**After** M2.3, M2.6, M3.16, M5.2

**Files** `src/nucleus/program_memory.npk`, `src/floor/x86_64/copy.asm`, `tests/kernel/copy_test.npk`

**Do** `outside(address, size)` checks both ends before constructing an `Outside`. Refuse an address at or above `0x7ffffffff000`, a range that crosses it or an overflowing sum with `EFAULT`. Only a checked range can reach the copy functions.

`copy_in_now(@o, bytes)` and `copy_out_now(@o, bytes)` use `rep movsb`. Stop on a missing or inaccessible page and return the number of bytes left. Never wait for the page. This lets [M7.10](07-files.md) release a file page before a retry. The nucleus refuses a byte transfer while holding a spin lock.

The original card mixed the fault path with processor setup, ABI conversions, atomics and waiting for pages. M5.18 through M5.21 below keep those parts and the performance requirement in the first preview. Waiting needs M5.8, which itself depends on the system call interface.

**Done when** copies that start, end or cross into nothing report the exact number of bytes in both directions. Check both ends against the kernel half. Test with `-cpu max` and `-cpu qemu64`. Faults on kernel storage still reach the normal handler.

**Must catch** a missing check of the upper end. A program could read the kernel through `write`.

**State** done (#90)

**As built** Only the [test](../../src/nucleus/copy_probe.npk) can create a program root. Its lower leaves must all be user mappings. It completes invalidations before returning from an edit. The floor checks the current root's flag and recognizes two exact instruction addresses. A slice can request a prefix of its checked range. An oversized slice remains entirely untransferred. See [the calling pattern](../patterns.md#copying-program-bytes).

### M5.4 Into the program and back

**After** M1.4, M1.6, M3.31, M5.18

**Files** `src/floor/x86_64/entry.asm`, `src/nucleus/enter.npk`, `tests/kernel/enter_test.{npk,asm}`

**Read** Intel SDM volume 2, `SYSCALL`, `SYSRET`, `SWAPGS`; `git show prototype-2:src/floor/x86_64/boot.asm`, from `syscall_entry`

**Do** `STAR` holds `0x23` and `0x10`, so that `sysret` gives the selectors `0x33` and `0x2b`. `FMASK` is `0x47700`: interrupts, direction, single step, I/O privilege, nested task and `AC` are off in the kernel.

`syscall_entry`: `swapgs`, keep the program's stack pointer at `%gs:0x10`, take the thread's stack from `%gs:0x08`, build the same frame as for traps. All of the traps:

- `sysret` with an address that isn't canonical faults in the kernel, on the program's stack. It also takes `rip` from `rcx` and the flags from `r11`, and a signal handler or a tracer may have changed one without the other. So use it only if all of this is true: `rcx` equals the frame's `rip`, `r11` equals its flags, the selectors are `0x33` and `0x2b`, `rip` is below `0x7ffffffff000`, and neither the trap nor the resume flag is set. Everything else goes back with `iretq`.
- `iretq` faults in the kernel as well, if the frame is wrong. So the last step before it checks the frame: these two selectors ([M15.20](15-screen-and-sound.md) adds those of 32-bit code), only flags that a program may have, an address in the lower half. If the address isn't, don't try it. The program gets its `SIGSEGV`.
- An NMI, a debug exception or a machine check can hit between `syscall` and `swapgs`, or after the `swapgs` on the way out. Then the code segment says "kernel", but `%gs` is still the program's. These three have stacks of their own ([M1.2](01-machine.md)), with the address of the processor's block at the top of each. If they hit the kernel, they read the base that they find, write ours, and put back exactly what they found. They don't use `swapgs`, and never switch threads. If they hit a program, they are traps like all others: `swapgs`, and the frame moves to the thread's stack, because a signal or a tracer can make the thread wait.
- A debug exception in the kernel isn't always a mistake of the kernel. A program can cause one, by a watchpoint on memory that the kernel copies, or on the word that `mov ss` loads: the processor reports that one only after the next instruction, and if this is `syscall`, it hits the first instruction of the kernel, on the program's stack. That's why vector 1 has a stack of its own. The kernel clears `DR6` and goes on, and nobody is told, as on Linux (tried on 7.0).
- After `swapgs` on the way in from a program, an `lfence` keeps the processor from guessing with the wrong base.
- There are two more ways in that nobody should use. `CSTAR`, for `syscall` in 32-bit code on AMD's processors, leads to an entry that ends the program. The MSR with the selector for `sysenter` is 0, which makes that instruction a fault.

A program can use vectors 3 and 4 itself (`int3`, `int 4`). All others with `int` give it a general protection fault.

Before returning to the program, drain [final actions](03-threads-and-time.md#m331-final-actions) on the thread's own stack while waiting is still allowed. Complete the final frame checks after the drain. Exercise this on both return paths.

The other registers a program sees: `fs` and `gs` bases are switched with the thread; `ds` and `es` are 0. `fsgsbase` is turned on if the processor has it. Then a program can change both bases without a call. So a switch saves those that the processor has, not those that `arch_prctl` was told.

**Done when** a program of a few lines of assembly calls the kernel 1,000,000 times and finds all its registers unchanged but `rax`, `rcx` and `r11`; it is interrupted by the timer while it does so; it returns to an address that isn't canonical, and gets a fault of its own; NMIs that arrive all the time, by QEMU's monitor command `nmi`, change nothing.

**Must catch** `sysret` used in every case: the test with the bad address must end in a kernel panic, not in a passed test; a base that a program has set with `wrfsbase` and that is lost at the next switch.

**State** open

### M5.5 System calls and their arguments

**After** M5.3, M5.4, M5.19

**Files** `src/linux/{table,arguments}.npk`, `scripts/check-calls.py`

**Do** `linux_call(thread, frame)` is one `pick` over the call's number, with one line for each call that exists. 385 numbers compile in 0.6 seconds to one jump table. The number is in the lower 32 bits of `rax`. Linux doesn't look at the upper ones: `0x100000027` is `getpid`. Everything else answers `ENOSYS`, also the numbers from `0x40000000` on, and the log names the number and the program once.

An argument is an `Arg` with a hidden number. It can only be converted: `arg_fd`, `arg_int32` (Linux ignores the upper half of an `int`), `arg_size` (`EINVAL` or `EFAULT` for sizes from 2⁶³ on, as the call says), `arg_address`, `arg_flags(known)`, which fails with `EINVAL` if a bit is set that isn't in `known`, and `arg_flags_ignoring` for old calls that ignore unknown bits. Which one is right is in the manual page, and the test on Linux decides.

`check-calls.py` compares the numbers in `table.npk` with `roadmap/syscalls.tsv` and the system's `unistd_64.h`: a call whose card is done must be there, under the right number.

**Done when** all 385 numbers and some beyond, called with zeros from a program, return without a panic, and the ones not there answer `ENOSYS`.

**Must catch** a call under its neighbour's number.

**State** open

### M5.6 Address spaces

**After** M2.14, M4.5, M4.6, M5.4

**Files** `src/nucleus/space.npk`, `src/kernel/space.npk`

**Do** A `Space` owns a root table whose upper 256 entries are the kernel's, and whose lower half starts empty. Switching to a thread with another space loads `cr3`. If the processor has `pcid`, each processor remembers the last six spaces it used under numbers 1 to 6, each with the generation that it has seen ([M4.5](04-all-processors.md)). It remembers a space by a number of 64 bits that is never used for another one, not by its address, which a new space can get. It switches back without a flush if the generation is still the same. A processor with only a remembered number needs no message. A new space that gets a number begins with a flush of it.

The nucleus offers `space_enter(space, address, page, rights)`, `space_remove(range)` and `space_change`. It refuses addresses outside of the lower half and pages that belong to the kernel. A thread of the kernel keeps the space that was there before, but may not use it. As long as any processor has a root loaded, the space stays alive.

Each table of the lowest level has a spin lock in its frame's record. Whoever looks at an entry or changes it holds this lock. The lock of the space's mappings isn't enough for that: whoever writes back a file or looks for memory starts from a frame, and must not wait for that one ([M7](07-files.md)).

Repeat the [M5.18 timer test](#m518-smap-and-the-access-flag) with a program page and a peer using a different root. Verify that the interrupted copy finishes in its own space, with no access granted to the peer.

When the last owner of a space goes, its tables and frames are given back piece by piece, with a chance to switch threads in between, because it can take a long time.

**Done when** 1,000 spaces with different content at the same address are entered in random order from 4 processors, and each sees its own; all frames are back at the end.

**Must catch** a number (`pcid`) used for a new space without a flush, also if the new space lies where an old one was.

**State** open

### M5.7 Mappings

**After** M2.15, M5.5, M5.6

**Files** `src/kernel/mappings.npk`, `src/linux/calls_memory.npk`, `tests/host/mappings.npk`, `tests/linux/mmap.npk`

**Read** `mmap(2)`, `munmap(2)`, `mprotect(2)`, `brk(2)`

**Do** A space has a `Tree` of mappings by their start. Each has a range, rights, flags, and what is behind it. The operations are on the tree first: enter, cut out (which can split one into two), change rights (which can split into three), and join neighbours that are the same. This part is pure and gets host tests. Then the page tables follow.

- `mmap` anonymous, private and shared, with a wish, `MAP_FIXED`, `MAP_FIXED_NOREPLACE`, `MAP_NORESERVE`, `MAP_POPULATE`, `MAP_STACK` and `MAP_GROWSDOWN`. Free places are searched from the top down. Below 64 KiB nothing can be mapped without the right to it. More than 65,530 mappings answer `ENOMEM`.
- `munmap` of a range that isn't mapped is no error. `mprotect` of one with a hole changes what is before the hole and answers `ENOMEM`.
- `brk` moves the end of the data, never into another mapping, and answers the old end if it can't.
- Each space counts what it has promised: private memory that can be written, and shared anonymous memory. `overcommit_memory` says what is refused. With 0, the default, only a single request that is larger than all memory and swap together. With 1, nothing. With 2, whatever brings the sum of all spaces above swap plus half of memory (`overcommit_ratio`, 50%).

**Done when** the pure part passes 1,000,000 random steps against a simple model with one entry for each page; `tests/linux/mmap.npk` makes 200 calls on Linux and prints the answers and the list of mappings, which are stored in `tests/linux/expected/`. Until programs can start, a test in the kernel makes the same calls and compares. From [M5.15](#m515-the-same-test-on-linux-and-npkos) on, the program runs on both.

**Must catch** a cut that forgets the part behind the hole.

**State** open

### M5.8 Page faults of programs

**After** M2.12, M5.7

**Files** `src/kernel/faults.npk`, `tests/linux/faults.npk`

**Do** The handler finds the mapping, compares the rights with what was tried, and gets the frame:

- Anonymous memory that is only read shows one common frame of zeros. The first write gets a frame of its own. The common one is never made writable, whatever its count of owners says.
- A write to a *private* mapping copies the frame if somebody else has it, too: another space after `fork`, or the cache of a file. If this space is the only owner by now, the frame is used as it is. A frame of the cache is never written that way.
- A *shared* mapping is never copied. Every side sees every write, also after `fork`.
- A fault just below a stack that grows makes it larger, down to the limit, but not closer than 1 MiB to the next mapping.
- Shared anonymous memory belongs to an object that all owners point to.
- Nothing there, or not allowed: `SIGSEGV` with the address and the reason (`SEGV_MAPERR`, `SEGV_ACCERR`). Behind the end of a file: `SIGBUS`.

If there is no frame, the program ends. [M10.2](10-storage.md) finds better ways.

Two threads can fault on the same page at once. The second one sees that the work is done. The table of mappings is locked with a sleeping lock while a fault is handled; [M16.6](16-performance.md) makes that faster.

A fault in the kernel's copy functions comes here, too, but every other fault in the kernel is a panic.

**Done when** `tests/linux/faults.npk` touches memory in every one of these ways with 4 threads. Until programs have threads ([M6.2](06-processes.md)), threads of the kernel do the same in one space, through the copy functions, and the results are compared with those from Linux; 10,000 faults at once on 4 processors on the same pages leave the right number of frames.

**Must catch** a copy that is skipped: parent and child see each other's writes; a copy that is made in a shared mapping: they don't. (Without `fork` the test shares a frame with a call only for tests.)

**State** open

### M5.9 Vector registers

**After** M5.6

**Files** `src/nucleus/vector.npk`, `src/floor/x86_64/{entry.asm,floor.ll}`, `tests/linux/vector.c`

**Read** Intel SDM volume 1, "Managing State Using the XSAVE Feature Set"

**Do** The kernel doesn't use these registers, so a program's values stay in them during a system call, and are only saved when another thread runs. Each thread has an area for them, aligned to 64 bytes. `cpuid` leaf `0xd` says how large it is: 832 bytes with AVX, about 2,700 with AVX-512, 11,000 with AMX.

Turn on what the processor has and we know: x87, SSE, AVX, AVX-512, protection keys. AMX only after a thread asked with `arch_prctl(ARCH_REQ_XCOMP_PERM)`, because of its size. Save with `xsavec` or `xsaveopt` if they are there, else `xsave`, else `fxsave`.

`xsavec` leaves gaps out, so where a register lies depends on what is in use. Programs never see that form. Signal frames, `ptrace` and core files have the standard one, with each part at the offset that leaf `0xd` names. `vector_standard` and `vector_from_standard` translate. What comes from a program is copied first and then checked: a bit that the processor doesn't know, in `MXCSR` or in the header, would fault in the kernel's `xrstor`.

A new program starts with control words `0x37f` and `0x1f80`, and everything else zero. Nothing of another program may be left in the registers.

**Done when** 8 threads on 2 processors, each with its own values in all registers, compute for 5 seconds and are never wrong (each in a space of its own, until [M6.2](06-processes.md)); a new program finds only zeros; both forms translate into each other without a loss, and a header with an unknown bit is refused; it works with `-cpu qemu64` (`fxsave` only) and `max`.

**Must catch** registers that aren't cleared for a new program.

**State** open

### M5.10 Reading a program

**After** M1.8

**Files** `src/formats/elf.npk`, `tests/host/elf_test.npk`, `scripts/make-elf.py`

**Read** the ELF part of the System V ABI; `execve(2)`; `git show prototype-2:src/kernel/elf.npk`

**Do** Turn an ELF file into a value that says everything the loader has to do, or fail with the error that Linux gives. The reader asks for each piece that it needs, because the headers can lie anywhere: first the 64 bytes at the beginning, then the table of program headers, then the interpreter's path.

npkos follows what Linux does with odd files, not what the ABI says about them. Linux 7.0 was asked with files made for the purpose, on 2026-12-31:

| Answer | For |
| :--- | :--- |
| `ENOEXEC` | wrong magic, another machine, a type other than `ET_EXEC` and `ET_DYN`, headers of a size other than 56, no headers, more than 1,170 of them (64 KiB), a table that goes beyond the end of the file, an empty file, text without `#!` |
| accepted | class, byte order, versions and size of the first header, whatever they say; segments out of order, or on top of each other (the later one wins), or of size 0; an alignment of 3; a segment that is longer than the file |
| `SIGSEGV`, when the old program is already gone | more bytes in the file than in memory, offset and address that differ modulo 4,096, address 0, addresses beyond the program's half, no `PT_LOAD` at all |

- `PT_INTERP` has 2 to 4,096 bytes with a zero at the end, else `ENOEXEC`. The path ends at its first zero.
- `PT_GNU_STACK` says whether the stack may be run, `PT_PHDR` goes into the auxiliary vector, `PT_GNU_PROPERTY` is kept, `PT_TLS` is not for the kernel.

Script parsing and looking up an interpreter need a separate decision about which file to read next. [M5.22](#m522-scripts-and-interpreter-lookup) covers both, with the hour of testing across all the readers before M5.12.

**Done when** the reader agrees with `readelf -lW` for the ELF programs in `/usr/bin` on the host and gives the answers of the table for the files that `scripts/make-elf.py` makes, including headers beyond the first 4 KiB. Every cut through the first 1,000 bytes of each file gives an answer without a trap.

**Must catch** a segment whose offset plus size overflows.

**State** done (#94)

**As built** [The reader](../../src/formats/elf.npk) reports the offset and size of each required read. The image borrows the complete table and exposes entries by index. It uses the first interpreter and the last stack and property entries. A table can have a mapped address even without a `PT_PHDR` entry. A mapping error leaves the interpreter checks available to the caller.

The [host comparison](../../research/2027-01-01-elf.md) agreed with `readelf -lW` on 1,670 ELF paths at both levels. The [fixtures](../../scripts/make-elf.py) caught a missing file-end overflow check at both levels. Compiler tests refuse an escaping [table](../../tests/refuse/return_elf_table.npk) or [path](../../tests/refuse/return_elf_path.npk).

### M5.11 Random numbers

**After** M1.13, M3.39, M5.5

**Files** `src/kernel/random.npk`, `src/structures/chacha.npk`, `src/linux/calls_first.npk`

**Read** RFC 8439; Bernstein, "Fast-key-erasure random-number generators", 2017

**Do** A pool of 256 bits that everything uncertain is hashed into: `rdseed` and `rdrand` where they are, the cycle counter at each interrupt, the boot loader's data, later the disk's times and a file from the last boot. The generator is ChaCha20: each request makes a new key first and gives out what follows, so that an earlier output can't be computed from a later state. Each processor has its own, and gets a new key from the pool every 60 seconds, faster just after boot.

`getrandom` waits until the pool has got 256 bits that we believe in, with `GRND_NONBLOCK` and `GRND_INSECURE` as in the manual. A processor's random instruction alone is believed for that, unless `random.trust_cpu=off`.

**Done when** ChaCha20 passes the vectors of the RFC on the host; two boots give different bytes; `ent` or PractRand finds nothing in 1 GiB, by hand.

**Must catch** a key that isn't replaced: the test reads the state after a request and must not find the output in it.

**State** open

### M5.12 Starting a program

**After** M1.12, M5.8, M5.9, M5.10, M5.11, M5.21, M5.22

**Files** `src/kernel/start.npk`, `src/linux/first_stack.npk`, `tests/linux/start.npk`

**Do** Map the segments: file data where it belongs, zeros behind it up to the end of the page and on. Rights come from the flags. A program that can be moved goes to `0x555555554000` plus a random offset, its interpreter to where `mmap` puts it. Everything that [M5.10](#m510-reading-a-program) can only find out while mapping ends the program with `SIGSEGV`.

The first stack, from high to low: the file's name, the strings of the environment and the arguments, `x86_64`, 16 random bytes, alignment, the auxiliary vector, zero, pointers to the environment, zero, pointers to the arguments, their number, to which `rsp` points and which is a multiple of 16. All registers are zero.

The vector has `AT_PHDR`, `AT_PHENT`, `AT_PHNUM`, `AT_PAGESZ`, `AT_BASE`, `AT_FLAGS`, `AT_ENTRY`, `AT_UID`, `AT_EUID`, `AT_GID`, `AT_EGID`, `AT_SECURE`, `AT_RANDOM`, `AT_HWCAP` (`cpuid` 1, `edx`), `AT_HWCAP2`, `AT_CLKTCK` (100), `AT_EXECFN`, `AT_PLATFORM`, `AT_MINSIGSTKSZ`, `AT_RSEQ_FEATURE_SIZE`, `AT_RSEQ_ALIGN`. There is no `AT_SYSINFO_EHDR` until [M16.4](16-performance.md), and glibc accepts that.

Stack, `mmap` area, program and `brk` each start at a random place: 22, 28, 28 and 18 bits of pages, as on Linux. For `mmap` and programs the number is `vm.mmap_rnd_bits`. Some distributions raise it to 32.

Until there are files, the program is the first module of the boot loader. Use [M1.12](01-machine.md#m112-the-command-line) for its arguments and environment. Each word returned by `next_init` makes one string. When `assigned` is true, join the name, `=` and the value, even for an argument after `--`.

**Done when** the test program prints its stack, its vector and its registers as relations ("argument 0 points into the strings"), the same on Linux and npkos; 1,000 starts give different addresses.

**Must catch** the rest of the last page of data not cleared: it shows bytes of the file.

**State** open

### M5.13 The first calls

**After** M3.23, M5.5, M5.12

**Files** `src/linux/{calls_first,calls_time}.npk`, `tests/linux/`

**Read** the [survey](../../research/2026-12-31-what-linux-programs-ask-for.md), programs 1, 2 and 4

**Do** What static programs need: `write`, `writev`, `exit`, `exit_group`, `arch_prctl` (`ARCH_SET_FS`, `ARCH_GET_FS`, `ARCH_SET_GS`, `ARCH_GET_GS`, and `ARCH_CET_STATUS` with `EINVAL`), `set_tid_address`, `getpid`, `gettid`, `clock_gettime`, `gettimeofday`, `time`, `uname`. And, with only the answers these programs need until their own cards replace them: `rt_sigaction`, `rt_sigprocmask`, `sigaltstack`, `prlimit64`, `set_robust_list`, `rseq` (`ENOSYS`), `fcntl` (`F_GETFD` on 0, 1 and 2), `fstat`, `ioctl` (`ENOTTY`), `readlinkat` (`ENOENT`).

Descriptors 1 and 2 are the console. Mark each short cut with `// until M6.6` and the like, so that `git grep` finds them.

**Done when** the three programs of the milestone print the same on Linux and npkos, at both levels of the kernel.

**Must catch** `%fs` that isn't set before the program goes on: C programs crash at once.

**State** open

### M5.14 Watching a program's calls

**After** M5.13

**Files** `src/linux/trace.npk`, `scripts/trace-diff.py`

**Do** With `trace` on the command line, the log gets each call and its answer like `strace` writes it: `write(1, 0x7ffc…, 14) = 14`, names for calls and errors, numbers for the rest, and text for paths. The table of names and kinds of arguments is made from `abi/calls.toml`, so that it can't disagree with the table of calls.

`trace-diff.py` reads such a log and the output of `strace` for the same program on Linux, leaves out addresses and times, and shows the first place where the two part ways. This is the tool for every program that behaves differently.

**Done when** the two traces of static hello have no difference, and a call that answers wrongly on purpose is pointed out.

**Must catch** a trace line that is mixed with one from another processor.

**State** open

### M5.15 The same test on Linux and npkos

**After** M5.13

**Files** `scripts/linux-test.py`, `tests/linux/cases.toml`, `scripts/test.sh`

**Do** As [verification.md](../verification.md#a-test-on-linux-and-npkos) says: build the programs (Nitpick ones against the compiler's own runtime, C ones static with the host's compiler), run each on the host, then boot npkos with it, and compare the outputs and the status. Several programs share one boot once there is `fork`.

A program says with one line when it can't run on this host, for example because it needs a newer Linux. Then its output from the last good run, stored in `tests/linux/expected/`, is used.

**Done when** all tests of this milestone run this way in CI in less than a minute.

**Must catch** a test that prints nothing on both sides.

**State** open

### M5.16 A program's mistakes are its own

**After** M5.13

**Files** `src/kernel/faults.npk`, `tests/linux/crash.npk`, `tests/fuzz/calls.npk`

**Do** Every exception in a program becomes a signal:

| Vector | Signal |
| :--- | :--- |
| 0, 16, 19 | `SIGFPE`. For 16 and 19 the reason comes from the status word of x87 or from `MXCSR`: `FPE_FLTDIV`, `FPE_FLTOVF`, `FPE_FLTUND`, `FPE_FLTRES`, `FPE_FLTINV` |
| 1, 3 | `SIGTRAP` |
| 6 | `SIGILL` |
| 11, 12, 17 | `SIGBUS` |
| 14 | `SIGSEGV`, or `SIGBUS` as in [M5.8](#m58-page-faults-of-programs) |
| all others | `SIGSEGV` |

Until M6 has signals, the program ends, with the status that a shell shows as 128 plus the signal, and the log has a line with the program, the address and the reason.

Then the opposite test: a program that makes random system calls with random arguments, mixed with values that are often interesting: -1, 0, the edges of the address space, its own memory, its own code. It prints its seed. The kernel must survive it. This runs for ten seconds in each pull request and for longer at night, and grows with every new call.

**Done when** each exception ends in the right status; and 10 million random calls don't stop the kernel, at both levels.

**Must catch** a call that adds a user's number with `+`: the random program finds the panic within a minute.

**State** open

### M5.17 The rest about memory

**After** M5.8, M5.15

**Files** `src/kernel/mappings.npk`, `src/linux/calls_memory.npk`, `tests/linux/memory.c`

**Do** `mremap` with all three flags; `madvise`: `DONTNEED`, `FREE`, `WILLNEED`, `POPULATE_READ` and `_WRITE`, `DONTFORK`, `WIPEONFORK`, `DONTDUMP`, `COLD` and `PAGEOUT`, `HUGEPAGE` and `NOHUGEPAGE` (accepted, without effect until M16), `GUARD_INSTALL` and `_REMOVE`, `HWPOISON` refused; `mincore`; `mlock`, `mlock2`, `munlock`, `mlockall`, `munlockall` with their limit; `mseal`; `pkey_alloc`, `pkey_free`, `pkey_mprotect`; `map_shadow_stack` answers `EOPNOTSUPP` until [M17.8](17-security.md); `memfd_secret` and `remap_file_pages`: see [syscalls.tsv](../syscalls.tsv).

**Done when** the tests on both systems agree, including the errors for each wrong argument.

**Must catch** `MADV_DONTNEED` that leaves the old content.

**State** open

### M5.18 SMAP and the access flag

**After** M5.3

**Files** `src/floor/x86_64/{copy,entry}.asm`, `src/nucleus/tables.npk`, `tests/kernel/copy_test.{npk,asm}`

**Do** Enable CR4.SMAP when the processor table permits it. Only the program access instructions may run with AC set. Bracket the repeat with `stac` and `clac`, including on a short copy. Clear AC on every kernel entry before any handler runs. Keep the interrupted flag with the thread until it resumes. M5.4 must also clear it in FMASK.

Keep a table of every site. Before text becomes read-only, arrange for a three-byte nop at each site on processors without SMAP, including when masked by `clearcpuid`. Never execute a feature instruction before selection. Account for deliberate user accesses in the live table tests without weakening their permission and invalidation checks.

**Done when** direct reads and writes fault with SMAP on, both copies still work, and a timer switch inside a copy leaves AC clear in the handler and the peer. Check the resumed copy, the fault exit, the patch table and both optimization levels on `max`, masked `max` and `qemu64`.

**Must catch** a fault return which skips the final `clac`.

**State** done (#91)

**As built** The [floor](../../src/floor/x86_64/copy.asm) starts with three-byte nops. After checking the processor table and before installing the final root it replaces three aligned eight-byte words on machines with SMAP. Each copy word includes both flag sites. The entry word replaces the jump to a portable AC clear with `clac` and padding. Both fault exits resume at the clear. M5.4 still needs the syscall mask.

[The timer test](../../tests/kernel/copy_turn.inc) waits for a hardware interrupt partway through the real input repeat. The scheduler only switches on the kernel root, so this test uses kernel buffers. The peer changes the last byte and the original worker checks AC immediately on return. The [copy test](../../tests/kernel/copy_test.asm) separately exercises user pages and denied direct accesses. Skipping either fault exit's `clac` failed the short-copy checks at both levels.

### M5.19 Complete structures and terminated text

**After** M5.1, M5.18

**Files** `src/nucleus/program_memory.npk`, `src/linux/abi/`, `tests/kernel/copy_test.npk`

**Do** Build `copy_in_as<T>` and `copy_out_as` around the ABI descriptions and checked ranges. Keep padding zero and decode only a complete value. Use the immediate transfers until M5.21. A short transfer reports `EFAULT` even if some output bytes reached the program.

For `copy_in_text(address, most)` check each part with `outside` before access. Stop at the first zero byte, including at a page end. Refuse an inaccessible required byte with `EFAULT` and a missing terminator within the bound with `ENAMETOOLONG`. Use fallible storage for a variable bound.

**Done when** no partial structure succeeds and a terminator just before a hole succeeds. Check every cut in the first four ABI records, gaps, empty strings and the length bound at both levels on `max` and `qemu64`.

**Must catch** reading across an inaccessible page after a valid terminator.

**State** done (#92)

**As built** Each [generated layout](../../src/linux/records.npk) pairs the exact width with the reader and writer of one record type. Both check the full range first. The reader decodes only after a complete transfer. Both directions leave gaps zero. The [copy probe](../../src/nucleus/copy_probe.npk) checks every cut in all four records, including the written prefix on `EFAULT`. Ignoring the input residual failed all four checks at both levels.

[Program text](../../src/nucleus/program_memory.npk) reserves the caller's bound with `bytes_new` and reads up to one page boundary at a time. Only the bytes before the first zero are visible. Extending the first read past a page ending in zero changed CR2 even though the right name came back. The test caught that change at both levels on `max` and `qemu64`. Both interfaces still use the immediate transfers until [M5.21](#m521-copies-that-can-wait-for-a-page).

### M5.20 Atomic words in a program

**After** M5.18

**Files** `src/nucleus/program_memory.npk`, `src/floor/x86_64/copy.asm`, `tests/kernel/copy_test.npk`

**Do** `outside_peek` reads an aligned 32-bit futex word atomically. `outside_exchange` compares and exchanges atomically and reports the observed word. Validate the complete word within the checked range. Neither operation waits. Permit only these operations under a spin lock. On fault the caller unlocks, brings the page in with an ordinary access of the same kind and tries again.

**Done when** comparison success, mismatch, alignment, a hole and a write to a read-only page work under a spin lock on `max` and `qemu64`. Verify the locked instruction and AC on both exits. Repeat with the common zero page and shared private pages in M5.21.

**Must catch** reporting a successful comparison when the page would first have to be copied.

**State** done (#93)

**As built** [The nucleus](../../src/nucleus/program_memory.npk) checks the first four bytes of an `Outside` and rejects unaligned addresses with `EINVAL`. [The floor](../../src/floor/x86_64/copy.asm) uses an aligned load and a locked comparison. Both return the observed word or a fault value just beyond the 32-bit range. The [boot test](../../tests/kernel/copy_test.asm) checks the actual opcodes and AC after success and failure.

The [probe](../../src/nucleus/copy_probe.npk) supplies a missing page or restores write permission after releasing the lock. Leaving the expected value in RAX on a fault made the read-only test fail at both levels on `max`, `qemu64` and KVM. The [fault tests](../../research/2027-01-01-atomic-words.md) cover the access codes seen on TCG and KVM. M5.21 still needs to exercise real page resolution and shared pages.

### M5.21 Copies that can wait for a page

**After** M5.8, M5.19, M5.20

**Files** `src/kernel/faults.npk`, `src/nucleus/program_memory.npk`, `src/floor/x86_64/copy.asm`, `tests/kernel/copy_test.npk`, `scripts/copy-cost.py`

**Do** Add `copy_in(@o, bytes)` and `copy_out(@o, bytes)` at distinct instruction sites. Let the usual page handler resolve a fault, including a wait for a file, then resume from the first uncopied byte. If resolution fails, report the exact residual. Keep immediate copies and atomics independent of the pager. Connect the ordinary path to structures and text. Reject copies under spin locks. Exercise M5.20 on shared pages, then retry after a writable fault outside the lock.

**Done when** both directions resume without repeating a prefix, a permanently missing page returns the exact remainder and a partial structure always reports an error. Repeat the range and fault matrix on `max` and `qemu64`. At `-O2` a copy of 8 bytes costs less than 60 cycles. Record the machine, command, date, measurement method and both directions on KVM.

**Must catch** a nonwaiting access that enters the pager or a resumed copy that starts at byte zero.

**State** open

### M5.22 Scripts and interpreter lookup

**After** M5.10

**Files** `src/formats/script.npk`, `src/kernel/interpreter.npk`, `tests/host/script_test.npk`, `scripts/{make-elf,make-scripts}.py`, `tests/fuzz/programs.py`

**Read** [Interpreter names and files on Linux 7.0](../../research/2027-01-01-interpreters.md) and `execve(2)`.

**Do** Choose between a script and ELF. Ask the caller for the named interpreter and propagate file errors. A missing file gives `ENOENT`. A directory or a file without execute permission gives `EACCES`. For a file named by `PT_INTERP`, a short header read gives `EIO`. A complete 64-byte header with the wrong magic or machine gives `ELIBBAD`. Check both a short script and the same script padded to 64 bytes.

For `#!` skip spaces and tabs before the interpreter. Require its name to end within the first 256 bytes or return `ENOEXEC`. Keep the rest as one argument, including internal blanks. Truncate the argument if necessary. Trim trailing blanks before a newline. Preserve them before a zero or end of file. A bare `#!` gives `EACCES`. With only blanks after it, check both `ENOEXEC` at a newline and `EACCES` at a zero or EOF.

**Done when** the reader and a test file provider reproduce all the answers above. Check the scripts in `/usr/bin`, cuts through the first 1,000 bytes of every input, and the exact boundaries of both kinds of name. Fuzz the complete ELF and script readers for at least one hour. Record the seed, command, machine, date and results and keep any failing input as a test.

**Must catch** taking the first 256 bytes of a longer interpreter name as a different complete name.

**State** done (#95)

**As built** The [reader](../../src/kernel/interpreter.npk) returns a borrowed request. The caller relays the lookup and supplies the next file ([N38](../../research/findings.md#n38-a-provider-that-receives-a-borrowed-name)). Five redirects can lead to an ELF program. A sixth script gives `ELOOP`. Byte 256 can end the name but cannot enter either string. When the first 255 bytes fill the window, trailing blanks are trimmed even at EOF.

The [host checks](../../research/2027-01-01-interpreters.md) covered 610 scripts and 1,670 ELF paths in `/usr/bin`. An hour with seed 522 passed at both levels. Accepting a truncated name failed the [generated cases](../../scripts/make-scripts.py) at both levels. Loading the images and building the argument vector remain with the startup and exec cards.
