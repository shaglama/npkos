# M6: Processes

Programs start others, talk to them with signals, wait for them, and share what Linux lets them share. After this milestone npkos has nearly all calls that don't concern files, about 130 of them.

**Ends with**: busybox's shell runs scripts with background jobs and `kill`; a test in C with 200 threads passes glibc's own checks of `pthread`; and each card's test program prints the same on Linux and npkos. (The Linux Test Project needs files, and follows in [M8.4](08-linux-userland.md).)

**Read first**: [Processes](../architecture.md#processes), [Locks](../architecture.md#locks), and in Linux's manual `clone(2)`, `signal(7)`, `futex(2)`, `credentials(7)`, `capabilities(7)`. These calls have many rules that no manual names. Whenever you are in doubt, write a small program and run it on Linux ([how](../verification.md#a-test-on-linux-and-npkos)).

The order of locks here: table of numbers, then `Process`, then `Handlers`, then the thread's own signals, then a futex bucket, then a run queue. Put the levels into `levels.npk` with the first card that needs them.

### M6.1 Numbers

**After** M4.9, M5.13

**Files** `src/kernel/numbers.npk`, `tests/host/numbers.npk`

**Do** A number belongs to a thread, and can at the same time name a process, a process group and a session. It stays taken as long as any of them has it. Looking one up happens at every `kill` and `wait`; it must not wait for others.

- New numbers are searched from the last one on, up to `pid_max`, then again from 300. So a number doesn't come back soon. `pid_max` is 32,768 at first, or 1,024 for each processor if that is more. systemd raises it to 4,194,304, the most that is possible.
- The table belongs to a `PidSpace`, and there is one of them for now. Namespaces of [M14.2](14-containers.md) nest them, and then one thread has a number in each. Let every function take the space as a parameter from the beginning.
- `thread_find(@space, number)` returns a `Ref`, or `ESRCH`.

**Done when** the host test gives out and returns numbers 1,000,000 times against a model, with a full table too (`EAGAIN`); on 4 processors nobody finds a thread under a wrong number.

**Must catch** a number that is given out while a process group still uses it.

**State** open

### M6.2 `clone`: what is shared

**After** M5.15, M5.17, M6.1

**Files** `src/kernel/process.npk`, `src/linux/calls_process.npk`, `tests/linux/clone.c`

**Read** `clone(2)`, `clone3(2)`, `fork(2)`

**Do** All five calls (`fork`, `vfork`, `clone`, `clone3`, and starting a thread of the kernel) become one function with a value that says what is shared. Objects that aren't shared are copied: `Files`, `Where`, `Handlers`, and `Space`, which is the [next card](#m63-fork-a-copy-of-the-memory).

- `clone3` takes a structure with its size, which says how much of it the program knows. 64, 80 and 88 bytes were published. Any size from 64 to 4,096 is accepted: bytes that are missing count as zero, and those beyond the 88 have to be zero, else `E2BIG`. Less than 64 is `EINVAL`, more than 4,096 is `E2BIG` (tried on Linux 7.0). Write `copy_in_growing` for this. Other calls with such a structure use it with their own smallest size.
- Combinations that Linux refuses with `EINVAL`: `THREAD` without `SIGHAND`, `SIGHAND` without `VM`, `NEWNS` with `FS`, and more; the test tries all pairs of flags on both systems, those without `VM` as soon as the [next card](#m63-fork-a-copy-of-the-memory) can copy memory.
- `PARENT_SETTID`, `CHILD_SETTID`, `CHILD_CLEARTID`, `SETTLS`, `PIDFD` (a descriptor comes with M6.18). `VFORK`: the parent waits until the child has started another program or ended.
- The child returns from the same call with 0. Its registers, vector registers and mask are the parent's; not its pending signals and timers. It has the parent's alternate stack, too, but not if it shares the memory and the parent doesn't wait (`VM` without `VFORK`).

`clone` with `THREAD`, `execve` and `exit_group` all change who belongs to a process. They do it under one lock of the process, one after the other. Once a process has begun to end, or one of its threads has begun an `execve`, no new thread can join.

If anything fails half way, everything made so far goes away, and the caller gets `EAGAIN` or `ENOMEM`.

**Done when** the tests agree with Linux; 10,000 threads that start and end leave no memory behind; two threads that call `clone` and `exit_group` at the same moment leave no thread behind; failure of the n-th allocation, for each n, does no harm.

**Must catch** a thread that joins a process that is ending.

**State** open

### M6.3 `fork`: a copy of the memory

**After** M6.2

**Files** `src/kernel/space.npk`, `src/nucleus/space.npk`, `tests/linux/fork.c`

**Read** `fork(2)`, `madvise(2)`

**Do** The child gets the same memory, and nothing is copied until somebody writes. What happens to a page depends on its mapping:

- **Private**, and the page is there: it is entered in the child's tables as well, and loses the right to write in both. The first one who writes gets a copy ([M5.8](05-first-programs.md)). This is also true for pages of a private mapping of a file that the parent has changed. They are its own by now, and the child has to see the change.
- **Private**, from a file and unchanged, or not there yet: nothing to do, a fault brings it.
- **Shared**: the child's mapping points to the same object. Nothing loses the right to write, and nothing is ever copied.
- `MADV_DONTFORK` leaves a mapping out, `MADV_WIPEONFORK` makes it empty in the child, and `mlock` isn't passed on.
- A page that a device uses at the moment is copied at once ([M9.16](09-devices.md)). Otherwise the parent's next write would get a new page, while the device goes on with the old one.

Then the parent's own translations are flushed on all processors where it runs. Until that is done, `fork` holds the lock of the mappings, so that other threads of the parent can neither fault nor change them.

If anything fails half way, everything made so far goes away, and the caller gets `ENOMEM`.

**Done when** the tests agree with Linux, among them a write of the child into shared memory, which the parent sees (mappings of files are tried in [M7.10](07-files.md), when there are files); 10,000 forks leave no memory behind, also if every second child changes its memory; a program with 1 GiB of touched memory forks in at most twice the time that Linux needs on the same machine; failure of the n-th allocation, for each n, does no harm.

**Must catch** the flush that is left out: the parent goes on writing into frames it shares with the child.

**State** open

### M6.4 Ending, and waiting for the end

**After** M6.3

**Files** `src/kernel/process.npk`, `src/linux/calls_process.npk`, `tests/linux/wait.c`

**Read** `exit_group(2)`, `wait(2)`, `waitid(2)`, and `PR_SET_CHILD_SUBREAPER` in `prctl(2)`

**Do** A thread that ends handles its robust futexes ([M6.10](#m610-futexes-with-an-owner-and-several-at-once)). If somebody else uses the same address space, it writes 0 to its `CLEARTID` address and wakes one waiter there. Then it lets go of everything. A parent that waits in `vfork` goes on as soon as the child has let go of the memory. When the last thread of a process has gone:

- its children get another parent: the nearest ancestor that asked for them, or process 1,
- its status, times and number remain until the parent has asked. Only a child whose signal is `SIGCHLD` goes away by itself, if the parent ignores that signal or has set `SA_NOCLDWAIT`. One that was made with another signal, or with none, waits for `__WCLONE` or `__WALL` (tried),
- the parent gets the signal that `clone` named, with the reason in `si_code`,
- a process group in which nobody has a parent in the session any more, and that has stopped members, gets `SIGHUP` and `SIGCONT`.

`wait4` and `waitid` with all options: `WNOHANG`, `WUNTRACED`, `WSTOPPED`, `WCONTINUED`, `WEXITED`, `WNOWAIT` (which leaves the child as it is, for the next one who asks), `__WALL`, `__WCLONE`, `__WNOTHREAD`, and by number, group, any, or descriptor. The end of process 1 stops the kernel with its status in the report.

**Done when** the tests agree with Linux for all options; 10,000 children that end while the parent waits, polls or ignores them are each counted once; no process stays as a zombie.

**Must catch** a child that ends between the parent's look and its sleep.

**State** open

### M6.5 `execve`

**After** M6.6

**Files** `src/kernel/start.npk`, `src/linux/calls_process.npk`, `tests/linux/exec.c`

**Read** `execve(2)`, `execveat(2)`

**Do** In two halves. The first can fail and leaves the caller as it was: open the file, read its headers, follow `#!` up to five times (one more is `ELOOP`), copy the arguments and the environment into the new address space. Limits: one string 131,072 bytes with its zero, all together a quarter of the stack limit, at least 128 KiB and at most 6 MiB: `E2BIG`. An empty list of arguments becomes one empty string.

Then the point of no return. If two threads call `execve` at once, one wins, and the other one ends like all the rest. The winner ends the others, also those that a signal or a tracer has stopped, waits for them without holding a lock that they need to end, and gets the process's number. If another process uses the same address space, `CLEARTID` is dealt with as at a thread's end ([M6.4](#m64-ending-and-waiting-for-the-end)), before the old memory is let go (tried).

- **New**: the memory, the name (the file's, 15 bytes), and the rights as in M6.13.
- **Gone**: the robust list, after it was worked off as at a thread's end; the alternate stack, `rseq`, and timers made with `timer_create`.
- **Stays**: the mask, waiting signals, ignored signals, `alarm` and the three interval timers (tried).
- **Back to the default**: signals with a handler, and the signal that the parent gets at the end, which is `SIGCHLD` again.
- Descriptors marked close-on-exec are closed. The table of files and the table of handlers can be shared with another process. Then this one gets a copy first.

If something fails now, the process ends with `SIGSEGV`.

`execveat` with `AT_EMPTY_PATH`, and `AT_EXECVE_CHECK`, which only asks. A file that somebody has open for writing answers `ETXTBSY`.

Until M7 has files, the programs of the boot modules can be started by their names.

**Done when** a chain of 1,000 programs, each starting the next, leaves no memory behind; a process with 8 busy threads starts another program from any of them, and from two of them at once.

**Must catch** a thread that a tracer or `SIGSTOP` holds, and for which `execve` waits forever; a handler of another process that is reset, because both shared the table.

**State** open

### M6.6 Signals: sending and blocking

**After** M6.4

**Files** `src/kernel/signals.npk`, `src/linux/calls_signals.npk`, `tests/linux/signals.c`

**Read** `signal(7)`, `sigaction(2)`, `kill(2)`, `rt_sigqueueinfo(2)`

**Do** A set of 64 bits says what waits, one for the thread and one for the process. Signals 1 to 31 wait at most once each; 32 to 64 are queued with their data. `RLIMIT_SIGPENDING` limits how many a user may have waiting. Above it, `rt_sigqueueinfo` answers `EAGAIN`, but `kill` still works: the signal is marked as waiting, only without data (tried).

`kill`, `tkill`, `tgkill`, `rt_sigqueueinfo`, `rt_tgsigqueueinfo`; `kill` with 0, -1 and negative groups. Who may send: the same real or effective user as the target's real or saved one, or `CAP_KILL`; `SIGCONT` to anyone in the session. `rt_sigaction`, `rt_sigprocmask` with a size of 8 only, `rt_sigpending`, `sigaltstack` (at least 2,048 bytes, else `ENOMEM`, even if `AT_MINSIGSTKSZ` says more).

`SIGKILL` and `SIGSTOP` can't be blocked, ignored or handled. Process 1 gets only signals that it handles, unless the kernel forces one. A signal for the process goes to its first thread if that doesn't block it, else to any thread that doesn't. Order: first those that the thread itself caused, then the lowest number.

A thread that waits is woken. One that is running on another processor gets a message, so that it enters the kernel.

**Done when** a table of all signals × blocked, ignored, default, handled × thread, process gives the same as on Linux.

**Must catch** a signal that arrives while the thread goes to sleep, and doesn't wake it.

**State** open

### M6.7 Signals: the handler and the way back

**After** M5.9, M6.6

**Files** `src/linux/signal_frame.npk`, `src/kernel/signals.npk`, `tests/linux/handler.c`

**Read** `sigreturn(2)`, `sigaltstack(2)`; the structures in `asm/sigcontext.h` and `asm/ucontext.h`

**Do** Before a thread returns to its program with a signal waiting, build on its stack, from high to low: the vector registers in the layout of `xsave`, aligned to 64 bytes, with Linux's marks (`0x46505853` in the reserved words, `0x46505845` behind the end); `siginfo`, 128 bytes; `ucontext` with all registers and the old mask; the address of the restorer. The kernel's `ucontext` isn't glibc's type of that name. It has 304 bytes: the registers at +40, a pointer to the vector registers among them, and the mask of 8 bytes at +296. `siginfo` follows at +304. On the host the vector registers have 2,696 bytes in the standard form ([M5.9](05-first-programs.md)), and 4 for the mark behind them.

Skip the 128 bytes below the stack pointer. If the handler wants the alternate stack, and the thread isn't on it yet, begin at its top instead. A nested handler goes on below the last one. The whole frame has to fit. The handler starts with the signal in `rdi`, the addresses of both structures in `rsi` and `rdx`, 0 in `rax`, and `rsp` 8 off a multiple of 16. The direction and trap flags are cleared, and the others stay as the program had them. The vector registers are those of a new program: `0x37f`, `0x1f80`, and zeros (tried).

`SA_ONSTACK`, `SA_NODEFER`, `SA_RESETHAND`, `SA_SIGINFO`, `SS_AUTODISARM`. If the frame can't be written, the thread gets `SIGSEGV`, and if that is what it was, the process ends.

`rt_sigreturn` reads everything back, and **nothing in it can be trusted**: selectors are ours, of the flags only those that a program can set itself, an address that isn't canonical must end in the program's fault, and `xsave`'s header is checked bit by bit before `xrstor` sees it. A `xrstor` that faults anyway is caught.

**Done when** a handler sees and changes each register, also the vector ones, and the program goes on with the changed ones; nested handlers 100 deep; a fuzzer that returns from random frames for a minute never stops the kernel.

**Must catch** flags taken over as they are: a program could turn off interrupts or allow itself I/O.

**State** open

### M6.8 Signals: calls that start again, stop and continue

**After** M6.7

**Files** `src/kernel/signals.npk`, `src/linux/calls_signals.npk`, `tests/linux/restart.c`

**Read** `signal(7)`, "Interruption of system calls and library functions by signal handlers"

**Do** A call that a signal ends has one of four answers, as the table in the manual says for each: start again always; start again if the handler has `SA_RESTART`; start again only if no handler runs; or `EINTR`. Starting again means that the instruction pointer goes back by 2 bytes and `rax` gets the number of the call.

Calls that wait for a length of time are special. After a handler, `nanosleep` answers `EINTR` and what is left, even with `SA_RESTART` (tried). But if the thread was only stopped and continued, and no handler ran, it goes on with what is left. For that the thread keeps the deadline, and `restart_syscall` goes on with it. [M6.15](#m615-sleeping-and-timers-for-programs) brings the calls that need this.

`SIGSTOP`, `SIGTSTP`, `SIGTTIN` and `SIGTTOU` stop all threads of the process, `SIGCONT` lets them go on, also if it is blocked or ignored. The parent hears of both unless it said `SA_NOCLDSTOP`. A stop signal removes a waiting `SIGCONT` and the other way round.

`rt_sigsuspend`, `pause`, `rt_sigtimedwait`.

**Done when** each call that can wait is interrupted with and without `SA_RESTART`, with and without a handler, and answers as on Linux; a process with 8 threads that is stopped and continued 1,000 times loses nothing.

**Must catch** a call that starts again although a handler without `SA_RESTART` ran.

**State** open

### M6.9 Futexes

**After** M6.6

**Files** `src/kernel/futex.npk`, `src/linux/calls_futex.npk`, `tests/linux/futex.c`, `tests/speed/futex.c`

**Read** `futex(2)`; Drepper, "Futexes Are Tricky", 2011

**Do** Waiters are in one table for the whole system, with 256 buckets for each processor that there is. The bucket follows from the key alone, so that whoever wakes looks where the others wait. The key is the address space and the address for private ones, the shared object or file and the offset in it for shared ones.

`FUTEX_WAIT`: queue up in the bucket, then read the word under the bucket's lock, then sleep. The read is `outside_peek` ([M5.20](05-first-programs.md#m520-atomic-words-in-a-program)), which doesn't wait for a page: if it isn't there, leave the bucket, touch the page, and start again with the key. `WAKE`, `WAIT_BITSET`, `WAKE_BITSET`, `REQUEUE`, `CMP_REQUEUE`, `WAKE_OP`. Times: relative for `WAIT`, absolute for the others, with `FUTEX_CLOCK_REALTIME` where it is allowed.

Two buckets are locked with `lock_two`. Two different keys can lead to the same bucket, which is then locked once. A waiter that is moved must know its new bucket: it takes the lock of the one it believes in, and looks again.

**Done when** glibc's mutexes, condition variables, barriers and semaphores pass with 1, 2 and 4 processors and 200 threads for a minute, and the same in a kernel whose table has a single bucket; a round trip between two threads costs less than twice Linux's on the same machine.

**Must catch** a word that is read before the thread has queued up.

**State** open

### M6.10 Futexes with an owner, and several at once

**After** M3.30, M6.9

**Files** `src/kernel/futex.npk`, `src/linux/calls_futex.npk`, `tests/linux/futex_owner.c`

**Read** `futex(2)`, "Priority-inheritance futexes"; `get_robust_list(2)`; `linux/futex.h`

**Do** A thread that ends, or that calls `execve`, walks its robust list in the program's memory, at most 2,048 entries, any of which can be nonsense. If a word still has the thread's number, it is replaced, in one atomic step, by `(word & 0x80000000) | 0x40000000`: the number goes, the bit for waiters stays, and the bit for "owner died" comes. Then one waiter wakes up. The entry in `list_op_pending` is handled last, and only once.

An entry whose pointer has bit 0 set is a lock with priority. It isn't only marked, but handed on: the waiter with the highest priority gets it, and finds the bit for "owner died" next to its own number.

With priority: `LOCK_PI`, `LOCK_PI2`, `TRYLOCK_PI`, `UNLOCK_PI`, `WAIT_REQUEUE_PI`, `CMP_REQUEUE_PI`. The word holds the owner's number and the bit for waiters, and the kernel lends the waiter's priority as `SleepLock` does. A circle answers `EDEADLK`.

The newer calls: `futex_waitv` for up to 128 words, `futex_wake`, `futex_wait`, `futex_requeue`, with words of 32 bits only, as on Linux.

**Done when** a process that is killed while it holds robust locks, with and without priority, leaves them usable (`EOWNERDEAD`); the three-thread inversion is solved with PI locks; a list that points to itself ends.

**Must catch** the bit for "owner died" on a lock that another thread has taken in the meantime.

**State** open

### M6.11 Restartable sequences and barriers

**After** M6.7

**Files** `src/linux/rseq.npk`, `src/linux/calls_process.npk`, `tests/linux/rseq.c`

**Read** `membarrier(2)`, `linux/rseq.h`

**Do** glibc registers an area for each thread with `rseq`. The auxiliary vector says how large it is: `AT_RSEQ_FEATURE_SIZE` is 28 for all fields up to `mm_cid`, and `AT_RSEQ_ALIGN` is 32. With that, glibc registers 32 bytes. (Linux 7.0 says 33 and 64, because of one more field.) Accept 32 bytes at a multiple of 32, and more at a multiple of what we announce. Less than 32 is `EINVAL`, also the 28 of our own answer (tried).

Before each return to the program after a switch, a move to another processor or a signal, write the processor's number, the node, and `mm_cid`, a small number that no other running thread of this address space has. If `rseq_cs` points to a sequence and the thread was inside it, it goes on at the abort address. The four bytes in front of that have to be the signature that it registered, else it gets `SIGSEGV` (tried). Inside or not, the pointer is cleared. This comes before the frame of a signal is built, so that the handler returns to the abort address. If the area can't be read, the thread gets `SIGSEGV`.

The newest part of `rseq`, a longer time slice on request (`rseq_slice_yield`), can wait: Ubuntu's Linux 7.0 answers `ENOSYS`, too.

`membarrier` with all its commands: a message to the processors that run a thread of this program, or of all that registered.

**Done when** a counter per processor, incremented by 8 threads on 4 processors with restartable sequences, is right after 10 seconds; glibc uses `sched_getcpu` without a call; a test of Dekker's algorithm that needs `membarrier` never finds both threads inside.

**Must catch** a sequence that isn't aborted after an interrupt that switched threads.

**State** open

### M6.12 Sessions and groups

**After** M6.6

**Files** `src/kernel/process.npk`, `src/linux/calls_process.npk`, `tests/linux/groups.c`

**Read** `credentials(7)`, `setpgid(2)`, `setsid(2)`

**Do** `setsid`, `getsid`, `setpgid`, `getpgid`, `getpgrp`, and `getppid`. The rules: a leader of a group can't start a session; a child can be moved only before it starts another program (`EACCES`) and only within the session (`EPERM`). `kill` to a group reaches every member once, also one that forks at that moment: the child gets the signal, or the `fork` starts again.

What terminals need is prepared: which group is in front, and what happens when the leader ends. [M7.14](07-files.md) uses it.

**Done when** the test runs all rules on both systems; 100 processes that fork as fast as they can are all gone after one `kill(-group, SIGKILL)`.

**Must catch** a child that escapes the signal to its group.

**State** open

### M6.13 Users and their rights

**After** M6.5

**Files** `src/kernel/credentials.npk`, `src/linux/calls_credentials.npk`, `tests/linux/credentials.c`

**Read** `credentials(7)`, `capabilities(7)`, `user_namespaces(7)`

**Do** `Credentials` is one value that is replaced as a whole: real, effective, saved and file-system user and group, up to 65,536 more groups, the five sets of 41 capabilities, the secure bits, "no new privileges". An operation that has started keeps the ones it started with; an open file keeps those of whoever opened it.

`setuid`, `setgid`, `setreuid`, `setregid`, `setresuid`, `setresgid`, `setfsuid`, `setfsgid`, `getgroups`, `setgroups` and the `get` forms; `capget` and `capset` with the three versions of their header; `PR_CAPBSET_*`, `PR_CAP_AMBIENT`, `PR_SET_SECUREBITS`, `PR_SET_KEEPCAPS`, `PR_SET_NO_NEW_PRIVS`.

`execve` computes the new sets by the formula in `capabilities(7)`, with the set-user-ID bit, capabilities of the file and the rules for user 0. A program that gains rights is marked: `AT_SECURE`, not traceable, no core file.

The only way to ask is `allowed(thread, capability, space)`. It takes a user namespace from the beginning, so that [M14.3](14-containers.md) doesn't touch every caller.

**Done when** the formula is a pure function that agrees with Linux for 100,000 random inputs (a helper program as root in QEMU's Linux writes the table); all calls agree for user 0 and for others.

**Must catch** a program with the set-user-ID bit that gets its rights in spite of "no new privileges".

**State** open

### M6.14 Limits and what was used

**After** M6.4

**Files** `src/kernel/limits.npk`, `src/linux/calls_process.npk`, `tests/linux/limits.c`

**Read** `getrlimit(2)`, `getrusage(2)`, `times(2)`

**Do** The 16 limits with their start values, `getrlimit`, `setrlimit`, `prlimit64`. Each one is enforced where the thing is counted: address space, data, stack, locked memory, processes per user, waiting signals, nice, real-time priority and time (`SIGXCPU` each second, then `SIGKILL`). `NOFILE`, `FSIZE` and `CORE` come with files.

Time used: the sum is exact, taken at each switch. How it divides into program and kernel is sampled by the timer, as on Linux. `getrusage`, `times`, page faults of both kinds, switches of both kinds, the largest size of memory. A child's use is added to its parent's when the parent has waited for it.

**Done when** a program that computes for 1 second shows 1 second of its own time to within 3%; each limit stops the program that breaks it in the same way as on Linux.

**Must catch** a limit that is checked with a sum that overflows.

**State** open

### M6.15 Sleeping and timers for programs

**After** M6.8

**Files** `src/kernel/timers_program.npk`, `src/linux/calls_time.npk`, `tests/linux/timers.c`

**Read** `clock_nanosleep(2)`, `timer_create(2)`, `setitimer(2)`, `clock_getres(2)`, `adjtimex(2)`

**Do** `nanosleep`, `clock_nanosleep`, `alarm`, `getitimer` and `setitimer` with three clocks, `timer_create`, `timer_settime`, `timer_gettime`, `timer_getoverrun`, `timer_delete` with `SIGEV_SIGNAL`, `NONE` and `THREAD_ID`.

Clocks 0 to 11: time of day, monotonic, raw, coarse ones, with sleep counted, TAI, time used by the process and the thread, and by others through negative numbers. `clock_settime`, `settimeofday`, `clock_adjtime` and `adjtimex`, with which `chrony` steers the rate and the offset. Setting the time wakes sleepers that wait for a time of day. `nanosleep` after a handler, and after a stop, as in [M6.8](#m68-signals-calls-that-start-again-stop-and-continue).

A thread allows 50 µs of slack (`PR_SET_TIMERSLACK`); real-time threads none.

**Done when** the tests agree with Linux, with times as relations; a timer of 100 µs runs 10,000 times and its overruns add up; `chrony` in a test keeps the clock within 1 ms of its source.

**Must catch** a timer whose signal waits and that queues a second one instead of counting an overrun; `nanosleep` that starts from the full time again after a stop.

**State** open

### M6.16 Calls for the scheduler

**After** M4.6, M6.13, M6.14

**Files** `src/linux/calls_schedule.npk`, `tests/linux/schedule.c`

**Read** `sched(7)`, `sched_setattr(2)`, `sched_setaffinity(2)`, `ioprio_set(2)`

**Do** `sched_yield`, `sched_setscheduler`, `sched_getscheduler`, `sched_setparam`, `sched_getparam`, `sched_get_priority_max` and `_min`, `sched_rr_get_interval`, `sched_setattr`, `sched_getattr`, `getpriority` (which answers 20 minus the value), `setpriority` for a process, a group and a user, `sched_setaffinity`, `sched_getaffinity` (which returns the number of bytes), `getcpu`, `ioprio_set` and `ioprio_get`, which are kept for [M10](10-storage.md).

Who may do what depends on the user, `CAP_SYS_NICE` and two limits. Compare `sched_setattr` requests and `sched_getattr` results with [the scheduling probe](../../research/2026-12-31-scheduling.md). Preserve `SCHED_EXT` on readback and use normal fair scheduling without a BPF scheduler, as on a Linux kernel built with the class enabled but inactive. Record whether the comparison host supports the class. Check explicit fair slices and the reset to the local default separately.

**Done when** the test agrees with Linux for each call, each class and each kind of user, and a thread tied to one processor never sees another.

**Must catch** an empty set of processors that is accepted: the thread would never run again.

**State** open

### M6.17 `prctl`, and other switches

**After** M6.13

**Files** `src/linux/calls_prctl.npk`, `tests/linux/prctl.c`

**Read** `prctl(2)` and its pages for each option; `arch_prctl(2)`, `personality(2)`

**Do** There are about 70 options, for several processors. Put each into `abi/prctl.toml` with one of three marks: does something, is remembered and read back, or answers `EINVAL` as on a Linux for x86-64 without that feature. Those that programs use most: `SET_NAME`, `SET_PDEATHSIG`, `SET_DUMPABLE`, `SET_CHILD_SUBREAPER`, `SET_VMA_ANON_NAME`, `SET_MM` (part of it), `SET_THP_DISABLE`, `SET_SPECULATION_CTRL`, `SET_SYSCALL_USER_DISPATCH` (Wine), `SET_TAGGED_ADDR_CTRL` (`EINVAL`), `SET_MDWE`, `FUTEX_HASH`, `SET_IO_FLUSHER`, `TIMING`, `SET_TSC`.

`arch_prctl`: also `ARCH_GET_CPUID` and `ARCH_SET_CPUID`, `ARCH_GET_XCOMP_*`, `ARCH_REQ_XCOMP_PERM`. `personality`: 0, `ADDR_NO_RANDOMIZE`, `READ_IMPLIES_EXEC` and asking with `0xffffffff`; others are remembered.

**Done when** a program that tries all options with several values gets the same answers on both systems, but for those listed with a reason.

**Must catch** an option that says it worked but does nothing: the list shows it.

**State** open

### M6.18 Descriptors for processes

**After** M6.4, M6.12, M6.13

**Files** `src/files/pidfd.npk`, `src/linux/calls_process.npk`, `tests/linux/pidfd.c`

**Read** `pidfd_open(2)`, `pidfd_send_signal(2)`, `pidfd_getfd(2)`

**Do** A minimal table of open files comes with this card: numbers, close-on-exec, reading and writing through a trait. [M7.4](07-files.md) makes it complete.

`pidfd_open` with `PIDFD_THREAD` and `PIDFD_NONBLOCK`, `CLONE_PIDFD`, `pidfd_send_signal` with its scopes, `pidfd_getfd`, `waitid(P_PIDFD)`, `process_mrelease`, `process_madvise`. The descriptor can be waited for with `poll` when the process ends, and `ioctl(PIDFD_GET_INFO)` tells about it, also after its end. A process that is gone is never confused with a new one of the same number: the descriptor holds the object, not the number.

**Done when** the tests agree with Linux for each of these calls, also for a process that has ended and for one whose number was given out again. (`CLONE_INTO_CGROUP` comes with [M14.5](14-containers.md).)

**Must catch** a signal through an old descriptor that reaches a new process; a descriptor with close-on-exec that is still open after `execve`.

**State** open

### M6.19 Watching another process: stops and registers

**After** M6.8, M6.13

**Files** `src/kernel/trace.npk`, `src/linux/calls_ptrace.npk`, `tests/linux/ptrace.c`

**Read** `ptrace(2)`, `process_vm_readv(2)`, `wait(2)`

**Do** What `strace` and sandboxes need. A thread that is traced can stand still for its tracer. Why it does so decides what `wait` reports and how it goes on, so each kind is a state of its own:

| Stop | When |
| :--- | :--- |
| signal | a signal is about to be delivered. The tracer lets it through, changes it, or drops it |
| before a call | the program has called, and nothing has run yet. The tracer can change the number and the arguments, or skip the call with -1 |
| after a call | the answer is there and can be changed |
| group | a stop signal stopped the whole process; only with `SEIZE`, else it looks like the first kind |
| interrupt | the tracer asked for it (`INTERRUPT`) |
| event | [M6.20](#m620-watching-another-process-steps-and-events) |

`TRACEME`, `ATTACH`, `SEIZE`, `INTERRUPT`, `LISTEN`, `DETACH`, `KILL`, `CONT`, `SYSCALL`, `SYSEMU`; `PEEK*`, `POKE*`; `GETREGS`, `SETREGS`, `GETFPREGS`, `GETREGSET` and `SETREGSET` for general, x87 and `xsave` state; `GETSIGINFO`, `SETSIGINFO`, `PEEKSIGINFO`, the mask; `GET_SYSCALL_INFO` and `SET_SYSCALL_INFO`; the options `TRACESYSGOOD` and `EXITKILL`. Waiting for a traced thread works as with `__WALL`. If the tracer ends, its threads go on, or end if it asked for that.

The tracer reads the registers from the frame on the stack of the thread that stands still. The nucleus checks that it does, and doesn't let it go on, or end by `SIGKILL`, in the middle of such a read. `fs_base` and the last five fields of `user_regs_struct` aren't in the frame. They come from the thread. What a tracer writes is checked like a signal frame. Writing to memory goes through copy on write, also where the program can't write.

Who may trace whom: the rules in "Ptrace access mode checking", `yama.ptrace_scope` 1, and never a program that gained rights.

`process_vm_readv`, `process_vm_writev`, `kcmp`.

**Done when** a small tracer in C prints the same for the test programs of this milestone as on Linux: calls, arguments, answers, signals; it changes calls, answers and signals, and the program sees that. (`strace` itself needs files, and follows in [M8.5](08-linux-userland.md).)

**Must catch** a tracer that sets the selector or the flags of the traced thread to forbidden values; a thread that runs the call first and stops afterwards.

**State** open

### M6.20 Watching another process: steps and events

**After** M6.19

**Files** `src/kernel/trace.npk`, `src/linux/calls_ptrace.npk`, `src/nucleus/enter.npk`, `tests/linux/ptrace_steps.c`

**Read** `ptrace(2)`, "PTRACE_SETOPTIONS" and "execve(2) under ptrace"; Intel SDM volume 3B, "Debug Registers"

**Do** What debuggers need.

- `SINGLESTEP` sets the trap flag in the thread's frame, and remembers that this wasn't the program's wish. `GETREGS` and signal frames don't show it; the program sees it with `pushf`, on Linux, too (tried). A step over `syscall` has to stop at the next instruction. The processor would run that one first, so the way back from the call brings the `SIGTRAP`. `SINGLEBLOCK`, `SYSEMU_SINGLESTEP`.
- The debug registers are at +848 of `struct user`, for `PEEKUSER` and `POKEUSER`. Addresses only in the program's half, no stop on I/O, no reserved bits. They are switched with the thread if it uses them.
- Events, with `GETEVENTMSG`: `fork`, `vfork`, `clone`, `exec`, `vfork` done, `exit`, and `seccomp`. A new child is traced from its first instruction on.
- `execve` by a thread that isn't the first one: the thread takes over the process's number, and the event's message says which number it had.
- A breakpoint is `int3`, written by the tracer into a page of its own copy ([M5.8](05-first-programs.md)).

**Done when** a small debugger in C sets breakpoints in a program with threads, steps through 100,000 instructions, watches a variable, follows `fork` both ways, and prints the same as on Linux. (`gdb` follows in [M8.5](08-linux-userland.md).)

**Must catch** a watchpoint that stays set for the next thread on this processor.

**State** open

### M6.21 `seccomp`

**After** M6.18, M6.20

**Files** `src/formats/classic_bpf.npk`, `src/kernel/filters.npk`, `src/linux/calls_seccomp.npk`, `tests/host/classic_bpf.npk`

**Read** `seccomp(2)`, `seccomp_unotify(2)`; McCanne and Jacobson, "The BSD Packet Filter", 1993

**Do** Classic BPF is a small language: 32-bit numbers, two registers, 16 cells, jumps only forward. The checker accepts a program of up to 4,096 instructions if every instruction is known, every jump lands inside, every cell is written before it is read on every way, no constant divides by 0 or shifts by more than 31, and the last instruction returns. Then running it can't fail, and it ends. A division by a register that is 0 ends the program with the answer 0. The interpreter is a pure function over the data: `seccomp_data` here, a packet in [M11.18](11-network.md).

For `seccomp` there is more: from the data it may load only whole words of 32 bits, out of the 64 bytes of `seccomp_data` and at multiples of 4, never through the index register. Constants, cells and the length are fine. The remainder (`BPF_MOD`) is refused here, but not in socket filters (tried). And all filters of a thread together have at most 32,768 instructions, where each filter counts 4 more than it has.

Strict mode; filters with `TSYNC`, `LOG`, `NEW_LISTENER`, `TSYNC_ESRCH`, `WAIT_KILLABLE_RECV`. All filters of a thread run, and the strictest answer wins, in the documented order. `RET_TRAP` sends `SIGSYS`, `RET_TRACE` asks the tracer, `RET_USER_NOTIF` asks another process through a descriptor. If a tracer has changed the call, all filters run again with the new one, without asking the tracer a second time. Setting a filter needs "no new privileges" or a capability.

Since each call pays for the filters: remember for each call's number if all filters together answer "allow" whatever the arguments are.

**Done when** the interpreter agrees with one on Linux (through a socket filter) for 100,000 random programs; the filters of Chrome, `bwrap` and systemd, stored in `tests/data/`, are accepted and give the same answers as on Linux.

**Must catch** a jump to one past the end; a tracer that turns a call into a forbidden one.

**State** open

### M6.22 Core files

**After** M6.7, M6.14

**Files** `src/formats/core_file.npk`, `src/kernel/core.npk`, `tests/linux/core.c`

**Read** `core(5)`

**Do** A signal whose default says so writes the process as an ELF file: a note with the registers of each thread (`NT_PRSTATUS`, `NT_FPREGSET`, `NT_X86_XSTATE`, `NT_SIGINFO`, `NT_PRPSINFO`, `NT_AUXV`, `NT_FILE`), and the mappings that `coredump_filter` chooses. `core_pattern` with its `%` signs, and with a pipe to a program or a socket, which systemd uses. `RLIMIT_CORE`. Never for a program with special rights, unless `suid_dumpable` says so.

All threads are stopped first. Holes stay holes in the file.

Files and pipes come with M7. Until then a kernel for tests sends the bytes over the serial port to the host.

**Done when** `gdb` on the host shows the stack of each of 5 threads and the variables from a core file of npkos.

**Must catch** the registers of the wrong thread in the first note: `gdb` shows a wrong place.

**State** open

### M6.23 Odds and ends

**After** M6.13

**Files** `src/linux/calls_system.npk`, `tests/linux/system.c`

**Read** `uname(2)`, `sysinfo(2)`, `syslog(2)`, `reboot(2)`, `sethostname(2)`

**Do** `uname`, `sethostname`, `setdomainname`; `sysinfo`; `syslog` with its actions over the log of [M1.11](01-machine.md); `reboot` with its two magic numbers: restart, halt, power off (`0x2000` to the port that ACPI names; the full way is [M18.6](18-real-machines.md)), and switching off the key combination; `iopl` and `ioperm`, which only `CAP_SYS_RAWIO` may use, and which answer `EPERM` in any case. `modify_ldt` answers `ENOSYS`, as on a Linux with that option turned off, until [M15.20](15-screen-and-sound.md) needs it for Wine.

Calls that Linux itself no longer has, such as `_sysctl` and `create_module`, answer `ENOSYS`. [syscalls.tsv](../syscalls.tsv) lists them.

**Done when** `poweroff` and `reboot` of busybox do what they say in QEMU, and `dmesg` shows the log.

**Must catch** `reboot` by a user without the right to it.

**State** open
