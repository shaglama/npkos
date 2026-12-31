# M6: Processes

Programs start others, talk to them with signals, wait for them, and share what Linux lets them share. After this milestone npkos has nearly all calls that don't concern files, about 130 of them.

**Ends with**: busybox's shell runs scripts with background jobs and `kill`; a test in C with 200 threads passes glibc's own checks of `pthread`; and LTP's groups for processes, signals, futexes and scheduling run with a short list of expected failures.

**Read first**: [Processes](../architecture.md#processes), [Locks](../architecture.md#locks), and in Linux's manual `clone(2)`, `signal(7)`, `futex(2)`, `credentials(7)`, `capabilities(7)`. These calls have many rules that no manual names. Whenever you are in doubt, write a small program and run it on Linux ([how](../verification.md#a-test-on-linux-and-npkos)).

The order of locks here: table of numbers, then `Process`, then `Handlers`, then the thread's own signals, then a futex bucket, then a run queue. Put the levels into `levels.npk` with the first card that needs them.

### M6.1 Numbers

**After** M5.13, M4.10

**Files** `src/kernel/numbers.npk`, `tests/host/numbers.npk`

**Do** A number belongs to a thread, and can at the same time name a process, a process group and a session. It stays taken as long as any of them has it. Looking one up happens at every `kill` and `wait`; it must not wait for others.

- New numbers are searched from the last one on, up to `pid_max` (32,768, or 1,024 per processor if that is more; at most 4,194,304), then again from 300. So a number doesn't come back soon.
- The table belongs to a `PidSpace`, and there is one of them for now. Namespaces of [M14.2](14-containers.md) nest them, and then one thread has a number in each. Let every function take the space as a parameter from the beginning.
- `thread_find(@space, number)` returns a `Ref`, or `ESRCH`.

**Done when** the host test gives out and returns numbers 1,000,000 times against a model, with a full table too (`EAGAIN`); on 4 processors nobody finds a thread under a wrong number.

**Must catch** a number that is given out while a process group still uses it.

**State** open

### M6.2 `clone`, `fork` and `vfork`

**After** M6.1, M5.8

**Files** `src/kernel/{process,space}.npk`, `src/linux/calls_process.npk`, `tests/linux/{fork,clone}.c`

**Read** `clone(2)`, `clone3(2)`, `fork(2)`

**Do** All five calls (`fork`, `vfork`, `clone`, `clone3`, and starting a thread of the kernel) become one function with a value that says what is shared. Objects that aren't shared are copied: `Space`, `Files`, `Where`, `Handlers`.

- `clone3` takes a structure of 64, 80 or 88 bytes. A longer one is fine if the rest is zero, else `E2BIG`. This rule holds for all structures with a size; write `copy_in_growing` for it.
- Combinations that Linux refuses with `EINVAL`: `THREAD` without `SIGHAND`, `SIGHAND` without `VM`, `NEWNS` with `FS`, and more; the test tries all pairs of flags on both systems.
- `PARENT_SETTID`, `CHILD_SETTID`, `CHILD_CLEARTID`, `SETTLS`, `PIDFD` (a descriptor comes with M6.17). `VFORK`: the parent waits until the child has started another program or ended.
- The child returns from the same call with 0. Its registers, vector registers, mask and alternate stack are the parent's; not its pending signals and timers.

Copying an address space: each mapping is copied, and each page is entered in both page tables without the right to write. Then the parent's own translations are flushed on all processors where it runs. `MADV_DONTFORK` and `WIPEONFORK` count. Page tables of file mappings needn't be copied; faults fill them.

If anything fails half way, everything made so far goes away, and the caller gets `EAGAIN` or `ENOMEM`.

**Done when** the tests agree with Linux; 10,000 forks leave no memory behind; a program with 1 GiB of touched memory forks in less than 10 ms under KVM; failure of the n-th allocation, for each n, does no harm.

**Must catch** the flush that is left out: the parent goes on writing into frames it shares with the child.

**State** open

### M6.3 `execve`

**After** M6.2

**Files** `src/kernel/start.npk`, `src/linux/calls_process.npk`, `tests/linux/exec.c`

**Read** `execve(2)`, `execveat(2)`

**Do** In two halves. The first can fail and leaves the caller as it was: open the file, look at the first page, follow `#!` up to four times, copy the arguments and the environment into the new address space. Limits: one string 128 KiB, all together a quarter of the stack limit, at least 128 KiB and at most 6 MiB: `E2BIG`. An empty list of arguments becomes one empty string.

Then the point of no return. All other threads of the process end. The thread that called gets the process's number. Signals with a handler go back to the default, ignored ones stay ignored, and the mask stays. The alternate stack, robust list, `rseq`, timers of the process and mappings are gone; descriptors marked close-on-exec are closed; a shared table of files is copied first. The name is the file's, 15 bytes. Rights change as in M6.12. If something fails now, the process ends with `SIGKILL`.

`execveat` with `AT_EMPTY_PATH`, and `AT_EXECVE_CHECK`, which only asks. A file that somebody has open for writing answers `ETXTBSY`.

Until M7 has files, the programs of the boot modules can be started by their names.

**Done when** a chain of 1,000 programs, each starting the next, leaves no memory behind; a process with 8 busy threads starts another program from any of them.

**Must catch** a descriptor with close-on-exec that stays open.

**State** open

### M6.4 Ending, and waiting for the end

**After** M6.2

**Files** `src/kernel/process.npk`, `src/linux/calls_process.npk`, `tests/linux/wait.c`

**Read** `exit_group(2)`, `wait(2)`, `waitid(2)`, and `PR_SET_CHILD_SUBREAPER` in `prctl(2)`

**Do** A thread that ends writes 0 to its `CLEARTID` address and wakes one waiter there, handles its robust futexes, and lets go of everything. When the last thread of a process has gone:

- its children get another parent: the nearest ancestor that asked for them, or process 1,
- its status, times and number remain until the parent has asked, unless the parent ignores `SIGCHLD` or has set `SA_NOCLDWAIT`,
- the parent gets the signal that `clone` named, with the reason in `si_code`,
- a process group in which nobody has a parent in the session any more, and that has stopped members, gets `SIGHUP` and `SIGCONT`.

`wait4` and `waitid` with all options: `WNOHANG`, `WUNTRACED`, `WSTOPPED`, `WCONTINUED`, `WEXITED`, `WNOWAIT`, `__WALL`, `__WCLONE`, `__WNOTHREAD`, and by number, group, any, or descriptor. The end of process 1 stops the kernel with its status in the report.

**Done when** the tests agree with Linux for all options; 10,000 children that end while the parent waits, polls or ignores them are each counted once; no process stays as a zombie.

**Must catch** a child that ends between the parent's look and its sleep.

**State** open

### M6.5 Signals: sending and blocking

**After** M6.4

**Files** `src/kernel/signals.npk`, `src/linux/calls_signals.npk`, `tests/linux/signals.c`

**Read** `signal(7)`, `sigaction(2)`, `kill(2)`, `rt_sigqueueinfo(2)`

**Do** A set of 64 bits says what waits, one for the thread and one for the process. Signals 1 to 31 wait at most once each; 32 to 64 are queued with their data, up to the limit `RLIMIT_SIGPENDING`, then `EAGAIN`.

`kill`, `tkill`, `tgkill`, `rt_sigqueueinfo`, `rt_tgsigqueueinfo`; `kill` with 0, -1 and negative groups. Who may send: the same real or effective user as the target's real or saved one, or `CAP_KILL`; `SIGCONT` to anyone in the session. `rt_sigaction`, `rt_sigprocmask` with a size of 8 only, `rt_sigpending`, `sigaltstack` (at least `AT_MINSIGSTKSZ`).

`SIGKILL` and `SIGSTOP` can't be blocked, ignored or handled. Process 1 gets only signals that it handles, unless the kernel forces one. A signal for the process goes to its first thread if that doesn't block it, else to any thread that doesn't. Order: first those that the thread itself caused, then the lowest number.

A thread that waits is woken. One that is running on another processor gets a message, so that it enters the kernel.

**Done when** a table of all signals × blocked, ignored, default, handled × thread, process gives the same as on Linux.

**Must catch** a signal that arrives while the thread goes to sleep, and doesn't wake it.

**State** open

### M6.6 Signals: the handler and the way back

**After** M6.5, M5.9

**Files** `src/linux/signal_frame.npk`, `src/kernel/signals.npk`, `tests/linux/handler.c`

**Read** `sigreturn(2)`, `sigaltstack(2)`; the structures in `asm/sigcontext.h` and `asm/ucontext.h`

**Do** Before a thread returns to its program with a signal waiting, build on its stack, from high to low: the vector registers in the layout of `xsave`, aligned to 64 bytes, with Linux's marks (`0x46505853` in the reserved words, `0x46505845` behind the end); `siginfo`, 128 bytes; `ucontext` with all registers and the old mask; the address of the restorer. Skip the 128 bytes below the stack pointer, unless the alternate stack is used. The handler starts with the signal in `rdi`, the addresses of both structures in `rsi` and `rdx`, 0 in `rax`, and `rsp` 8 off a multiple of 16.

`SA_ONSTACK`, `SA_NODEFER`, `SA_RESETHAND`, `SA_SIGINFO`, `SS_AUTODISARM`. If the frame can't be written, the thread gets `SIGSEGV`, and if that is what it was, the process ends.

`rt_sigreturn` reads everything back, and **nothing in it can be trusted**: selectors are ours, of the flags only those that a program can set itself, an address that isn't canonical must end in the program's fault, and `xsave`'s header is checked bit by bit before `xrstor` sees it. A `xrstor` that faults anyway is caught.

**Done when** a handler sees and changes each register, also the vector ones, and the program goes on with the changed ones; nested handlers 100 deep; a fuzzer that returns from random frames for a minute never stops the kernel.

**Must catch** flags taken over as they are: a program could turn off interrupts or allow itself I/O.

**State** open

### M6.7 Signals: calls that start again, stop and continue

**After** M6.6

**Files** `src/kernel/signals.npk`, `src/linux/calls_signals.npk`, `tests/linux/restart.c`

**Read** `signal(7)`, "Interruption of system calls and library functions by signal handlers"

**Do** A call that a signal ends has one of four answers, as the table in the manual says for each: start again always; start again if the handler has `SA_RESTART`; start again only if no handler runs; or `EINTR`. Starting again means that the instruction pointer goes back by 2 bytes and `rax` gets the number of the call. Calls with a relative time go on with what is left of it: `restart_syscall` and a deadline that the thread keeps.

`SIGSTOP`, `SIGTSTP`, `SIGTTIN` and `SIGTTOU` stop all threads of the process, `SIGCONT` lets them go on, also if it is blocked or ignored. The parent hears of both unless it said `SA_NOCLDSTOP`. A stop signal removes a waiting `SIGCONT` and the other way round.

`rt_sigsuspend`, `pause`, `rt_sigtimedwait`.

**Done when** each call that can wait is interrupted with and without `SA_RESTART`, with and without a handler, and answers as on Linux; a process with 8 threads that is stopped and continued 1,000 times loses nothing.

**Must catch** `nanosleep` that starts from the full time again after each signal.

**State** open

### M6.8 Futexes

**After** M5.13, M6.2

**Files** `src/kernel/futex.npk`, `src/linux/calls_futex.npk`, `tests/linux/futex.c`, `tests/speed/futex.c`

**Read** `futex(2)`; Drepper, "Futexes Are Tricky", 2011

**Do** Waiters are in a table of 256 buckets for each processor, by a key: address space and address for private ones, the shared object or file and the offset in it for shared ones.

`FUTEX_WAIT`: queue up in the bucket, then read the word under the bucket's lock, then sleep. The read mustn't wait for a page: if it isn't there, leave the bucket, touch the page, start again. `WAKE`, `WAIT_BITSET`, `WAKE_BITSET`, `REQUEUE`, `CMP_REQUEUE`, `WAKE_OP`. Times: relative for `WAIT`, absolute for the others, with `FUTEX_CLOCK_REALTIME` where it is allowed.

Two buckets are locked with `lock_two`. A waiter that is moved must know its new bucket: it takes the lock of the one it believes in, and looks again.

**Done when** glibc's mutexes, condition variables, barriers and semaphores pass with 1, 2 and 4 processors and 200 threads for a minute; a round trip between two threads costs less than twice Linux's on the same machine.

**Must catch** a word that is read before the thread has queued up.

**State** open

### M6.9 Futexes with an owner, and several at once

**After** M6.8, M3.9

**Files** `src/kernel/futex.npk`, `src/linux/calls_futex.npk`, `tests/linux/futex_owner.c`

**Read** `futex(2)`, "Priority-inheritance futexes"; `get_robust_list(2)`; `linux/futex.h`

**Do** A thread that ends walks its robust list in the program's memory, at most 2,048 entries, any of which can be nonsense. Each lock that it still has gets the bit `0x40000000`, and one waiter wakes up. The entry in `list_op_pending` is handled last.

With priority: `LOCK_PI`, `LOCK_PI2`, `TRYLOCK_PI`, `UNLOCK_PI`, `WAIT_REQUEUE_PI`, `CMP_REQUEUE_PI`. The word holds the owner's number and the bit for waiters, and the kernel lends the waiter's priority as `SleepLock` does. A circle answers `EDEADLK`.

The newer calls: `futex_waitv` for up to 128 words, `futex_wake`, `futex_wait`, `futex_requeue`, with words of 32 bits only, as on Linux.

**Done when** a process that is killed while it holds robust locks leaves them usable (`EOWNERDEAD`); the three-thread inversion is solved with PI locks; a list that points to itself ends.

**Must catch** the bit for "owner died" on a lock that another thread has taken in the meantime.

**State** open

### M6.10 Restartable sequences and barriers

**After** M6.6

**Files** `src/linux/rseq.npk`, `src/linux/calls_process.npk`, `tests/linux/rseq.c`

**Read** `membarrier(2)`, `linux/rseq.h`

**Do** glibc registers an area of 32 bytes per thread with `rseq`. Before each return to the program after a switch, a move to another processor or a signal, write the processor's number, the node, and `mm_cid`, a small number that no other running thread of this address space has. If `rseq_cs` points to a sequence and the thread was inside it, it goes on at the abort address, but only if the four bytes in front of that are the signature it registered. Otherwise clear the pointer. If the area can't be read, the thread gets `SIGSEGV`.

Tell programs the size and alignment in the auxiliary vector.

The newest part of `rseq`, a longer time slice on request (`rseq_slice_yield`), can wait: Ubuntu's Linux 7.0 answers `ENOSYS`, too.

`membarrier` with all its commands: a message to the processors that run a thread of this program, or of all that registered.

**Done when** a counter per processor, incremented by 8 threads on 4 processors with restartable sequences, is right after 10 seconds; glibc uses `sched_getcpu` without a call; the test of `membarrier` in LTP passes.

**Must catch** a sequence that isn't aborted after an interrupt that switched threads.

**State** open

### M6.11 Sessions and groups

**After** M6.5

**Files** `src/kernel/process.npk`, `src/linux/calls_process.npk`, `tests/linux/groups.c`

**Read** `credentials(7)`, `setpgid(2)`, `setsid(2)`

**Do** `setsid`, `getsid`, `setpgid`, `getpgid`, `getpgrp`, and `getppid`. The rules: a leader of a group can't start a session; a child can be moved only before it starts another program (`EACCES`) and only within the session (`EPERM`). `kill` to a group reaches every member once, also one that forks at that moment: the child gets the signal, or the `fork` starts again.

What terminals need is prepared: which group is in front, and what happens when the leader ends. [M7.14](07-files.md) uses it.

**Done when** the test runs all rules on both systems; 100 processes that fork as fast as they can are all gone after one `kill(-group, SIGKILL)`.

**Must catch** a child that escapes the signal to its group.

**State** open

### M6.12 Users and their rights

**After** M6.3

**Files** `src/kernel/credentials.npk`, `src/linux/calls_credentials.npk`, `tests/linux/credentials.c`

**Read** `credentials(7)`, `capabilities(7)`, `user_namespaces(7)`

**Do** `Credentials` is one value that is replaced as a whole: real, effective, saved and file-system user and group, up to 65,536 more groups, the five sets of 41 capabilities, the secure bits, "no new privileges". An operation that has started keeps the ones it started with; an open file keeps those of whoever opened it.

`setuid`, `setgid`, `setreuid`, `setregid`, `setresuid`, `setresgid`, `setfsuid`, `setfsgid`, `getgroups`, `setgroups` and the `get` forms; `capget` and `capset` with the three versions of their header; `PR_CAPBSET_*`, `PR_CAP_AMBIENT`, `PR_SET_SECUREBITS`, `PR_SET_KEEPCAPS`, `PR_SET_NO_NEW_PRIVS`.

`execve` computes the new sets by the formula in `capabilities(7)`, with the set-user-ID bit, capabilities of the file and the rules for user 0. A program that gains rights is marked: `AT_SECURE`, not traceable, no core file.

The only way to ask is `allowed(thread, capability, space)`. It takes a user namespace from the beginning, so that [M14.3](14-containers.md) doesn't touch every caller.

**Done when** the formula is a pure function that agrees with Linux for 100,000 random inputs (a helper program as root in QEMU's Linux writes the table); all calls agree for user 0 and for others.

**Must catch** a program with the set-user-ID bit that gets its rights in spite of "no new privileges".

**State** open

### M6.13 Limits and what was used

**After** M6.4

**Files** `src/kernel/limits.npk`, `src/linux/calls_process.npk`, `tests/linux/limits.c`

**Read** `getrlimit(2)`, `getrusage(2)`, `times(2)`

**Do** The 16 limits with their start values, `getrlimit`, `setrlimit`, `prlimit64`. Each one is enforced where the thing is counted: address space, data, stack, locked memory, processes per user, waiting signals, nice, real-time priority and time (`SIGXCPU` each second, then `SIGKILL`). `NOFILE`, `FSIZE` and `CORE` come with files.

Time used: the sum is exact, taken at each switch. How it divides into program and kernel is sampled by the timer, as on Linux. `getrusage`, `times`, page faults of both kinds, switches of both kinds, the largest size of memory. A child's use is added to its parent's when the parent has waited for it.

**Done when** a program that computes for 1 second shows 1 second of its own time to within 3%; each limit stops the program that breaks it in the same way as on Linux.

**Must catch** a limit that is checked with a sum that overflows.

**State** open

### M6.14 Sleeping and timers for programs

**After** M6.7

**Files** `src/kernel/timers_program.npk`, `src/linux/calls_time.npk`, `tests/linux/timers.c`

**Read** `clock_nanosleep(2)`, `timer_create(2)`, `setitimer(2)`, `clock_getres(2)`, `adjtimex(2)`

**Do** `nanosleep`, `clock_nanosleep`, `alarm`, `getitimer` and `setitimer` with three clocks, `timer_create`, `timer_settime`, `timer_gettime`, `timer_getoverrun`, `timer_delete` with `SIGEV_SIGNAL`, `NONE` and `THREAD_ID`.

Clocks 0 to 11: time of day, monotonic, raw, coarse ones, with sleep counted, TAI, time used by the process and the thread, and by others through negative numbers. `clock_settime`, `settimeofday`, `clock_adjtime` and `adjtimex`, with which `chrony` steers the rate and the offset. Setting the time wakes sleepers that wait for a time of day.

A thread allows 50 µs of slack (`PR_SET_TIMERSLACK`); real-time threads none.

**Done when** the tests agree with Linux, with times as relations; a timer of 100 µs runs 10,000 times and its overruns add up; `chrony` in a test keeps the clock within 1 ms of its source.

**Must catch** a timer whose signal waits and that queues a second one instead of counting an overrun.

**State** open

### M6.15 Calls for the scheduler

**After** M6.12, M4.6

**Files** `src/linux/calls_schedule.npk`, `tests/linux/schedule.c`

**Read** `sched(7)`, `sched_setattr(2)`, `sched_setaffinity(2)`, `ioprio_set(2)`

**Do** `sched_yield`, `sched_setscheduler`, `sched_getscheduler`, `sched_setparam`, `sched_getparam`, `sched_get_priority_max` and `_min`, `sched_rr_get_interval`, `sched_setattr`, `sched_getattr`, `getpriority` (which answers 20 minus the value), `setpriority` for a process, a group and a user, `sched_setaffinity`, `sched_getaffinity` (which returns the number of bytes), `getcpu`, `ioprio_set` and `ioprio_get`, which are kept for [M10](10-storage.md).

Who may do what depends on the user, `CAP_SYS_NICE` and two limits. `SCHED_EXT` answers `EINVAL`.

**Done when** LTP's tests of these calls pass, and a thread tied to one processor never sees another.

**Must catch** an empty set of processors that is accepted: the thread would never run again.

**State** open

### M6.16 `prctl`, and other switches

**After** M6.12

**Files** `src/linux/calls_prctl.npk`, `tests/linux/prctl.c`

**Read** `prctl(2)` and its pages for each option; `arch_prctl(2)`, `personality(2)`

**Do** There are about 70 options, for several processors. Put each into `abi/prctl.toml` with one of three marks: does something, is remembered and read back, or answers `EINVAL` as on a Linux for x86-64 without that feature. Those that programs use most: `SET_NAME`, `SET_PDEATHSIG`, `SET_DUMPABLE`, `SET_CHILD_SUBREAPER`, `SET_VMA_ANON_NAME`, `SET_MM` (part of it), `SET_THP_DISABLE`, `SET_SPECULATION_CTRL`, `SET_SYSCALL_USER_DISPATCH` (Wine), `SET_TAGGED_ADDR_CTRL` (`EINVAL`), `SET_MDWE`, `FUTEX_HASH`, `SET_IO_FLUSHER`, `TIMING`, `SET_TSC`.

`arch_prctl`: also `ARCH_GET_CPUID` and `ARCH_SET_CPUID`, `ARCH_GET_XCOMP_*`, `ARCH_REQ_XCOMP_PERM`. `personality`: 0, `ADDR_NO_RANDOMIZE`, `READ_IMPLIES_EXEC` and asking with `0xffffffff`; others are remembered.

**Done when** a program that tries all options with several values gets the same answers on both systems, but for those listed with a reason.

**Must catch** an option that says it worked but does nothing: the list shows it.

**State** open

### M6.17 Descriptors for processes

**After** M6.4, M6.11

**Files** `src/files/pidfd.npk`, `src/linux/calls_process.npk`, `tests/linux/pidfd.c`

**Read** `pidfd_open(2)`, `pidfd_send_signal(2)`, `pidfd_getfd(2)`

**Do** A minimal table of open files comes with this card: numbers, close-on-exec, reading and writing through a trait. [M7.4](07-files.md) makes it complete.

`pidfd_open` with `PIDFD_THREAD` and `PIDFD_NONBLOCK`, `CLONE_PIDFD`, `pidfd_send_signal` with its scopes, `pidfd_getfd`, `waitid(P_PIDFD)`, `process_mrelease`. The descriptor can be waited for with `poll` when the process ends, and `ioctl(PIDFD_GET_INFO)` tells about it, also after its end. A process that is gone is never confused with a new one of the same number: the descriptor holds the object, not the number.

**Done when** the tests agree; systemd's use of them works: `CLONE_PIDFD | CLONE_INTO_CGROUP`, `PIDFD_GET_INFO`.

**Must catch** a signal through an old descriptor that reaches a new process.

**State** open

### M6.18 Watching another process

**After** M6.7, M6.12

**Files** `src/kernel/trace.npk`, `src/linux/calls_ptrace.npk`, `tests/linux/ptrace.c`

**Read** `ptrace(2)`, `process_vm_readv(2)`

**Do** For `strace`, `gdb` and sandboxes. `TRACEME`, `ATTACH`, `SEIZE`, `INTERRUPT`, `LISTEN`, `DETACH`, `KILL`; `PEEK*`, `POKE*`; `GETREGS`, `SETREGS`, `GETFPREGS`, `GETREGSET` and `SETREGSET` for general, x87 and `xsave` state; `CONT`, `SYSCALL`, `SINGLESTEP`, `SINGLEBLOCK`, `SYSEMU`; `GETSIGINFO`, `SETSIGINFO`, `PEEKSIGINFO`, the mask; `GET_SYSCALL_INFO` and `SET_SYSCALL_INFO`; all options and the events for `fork`, `exec`, `exit` and `seccomp`; the debug registers through `PEEKUSER` offsets.

The traced thread stops at its next way out of the kernel and waits for its tracer. The tracer reads the registers from the frame on its stack, which only works while it is stopped: the nucleus checks this. What a tracer writes is checked like a signal frame. Writing to memory goes through copy on write, also where the program can't write.

Who may trace whom: the rules in "Ptrace access mode checking", `yama.ptrace_scope` 1, and never a program that gained rights.

`process_vm_readv`, `process_vm_writev`, `kcmp`.

**Done when** `strace` and `gdb` from Debian work on a program with threads: break, step, watch a variable, change it, `fork` followed both ways.

**Must catch** a tracer that sets the selector or the flags of the traced thread to forbidden values.

**State** open

### M6.19 `seccomp`

**After** M6.18

**Files** `src/formats/classic_bpf.npk`, `src/kernel/filters.npk`, `src/linux/calls_seccomp.npk`, `tests/host/classic_bpf.npk`

**Read** `seccomp(2)`, `seccomp_unotify(2)`; McCanne and Jacobson, "The BSD Packet Filter", 1993

**Do** Classic BPF is a small language: 32-bit numbers, two registers, 16 cells, jumps only forward. The checker accepts a program of up to 4,096 instructions if every jump lands inside, every cell is written before it is read, and the last instruction returns. Then running it can't fail, and it ends. The interpreter is a pure function over the data: `seccomp_data` here, a packet in [M11.17](11-network.md).

Strict mode; filters with `TSYNC`, `LOG`, `NEW_LISTENER`, `TSYNC_ESRCH`, `WAIT_KILLABLE_RECV`. All filters of a thread run, and the strictest answer wins, in the documented order. `RET_TRAP` sends `SIGSYS`, `RET_TRACE` asks the tracer, `RET_USER_NOTIF` asks another process through a descriptor. Setting a filter needs "no new privileges" or a capability.

Since each call pays for the filters: remember for each call's number if the answer is "allow" whatever the arguments are.

**Done when** the interpreter agrees with one on Linux (through a socket filter) for 100,000 random programs; the filters of Chrome, `bwrap` and systemd are accepted and do what they say.

**Must catch** a jump to one past the end.

**State** open

### M6.20 Core files

**After** M6.6, M6.13

**Files** `src/formats/core_file.npk`, `src/kernel/core.npk`, `tests/linux/core.c`

**Read** `core(5)`

**Do** A signal whose default says so writes the process as an ELF file: a note with the registers of each thread (`NT_PRSTATUS`, `NT_FPREGSET`, `NT_X86_XSTATE`, `NT_SIGINFO`, `NT_PRPSINFO`, `NT_AUXV`, `NT_FILE`), and the mappings that `coredump_filter` chooses. `core_pattern` with its `%` signs, and with a pipe to a program or a socket, which systemd uses. `RLIMIT_CORE`. Never for a program with special rights, unless `suid_dumpable` says so.

All threads are stopped first. Holes stay holes in the file.

It is written with M7's files. Until then the test reads it from the pipe.

**Done when** `gdb` shows the stack of each of 5 threads and the variables from a core file of npkos.

**Must catch** the registers of the wrong thread in the first note: `gdb` shows a wrong place.

**State** open

### M6.21 Odds and ends

**After** M6.12

**Files** `src/linux/calls_system.npk`, `tests/linux/system.c`

**Read** `uname(2)`, `sysinfo(2)`, `syslog(2)`, `reboot(2)`, `sethostname(2)`, `acct(2)`

**Do** `uname`, `sethostname`, `setdomainname`; `sysinfo`; `syslog` with its actions over the log of [M1.11](01-machine.md); `reboot` with its two magic numbers: restart, halt, power off (`0x2000` to the port that ACPI names; the full way is [M18.5](18-real-machines.md)), and switching off the key combination; `vhangup`; `acct`; `iopl` and `ioperm`, which only `CAP_SYS_RAWIO` may use, and which answer `EPERM` in any case; `modify_ldt`, which answers `ENOSYS`, as with that option turned off; `lsm_get_self_attr` and its relatives.

Calls that Linux itself no longer has, such as `_sysctl` and `create_module`, answer `ENOSYS`. [syscalls.tsv](../syscalls.tsv) lists them.

**Done when** `poweroff` and `reboot` of busybox do what they say in QEMU, and `dmesg` shows the log.

**Must catch** `reboot` by a user without the right to it.

**State** open
